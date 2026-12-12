using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using KeePassLib;
using KeePassLib.Security;

namespace MessengerDock {
    // An SSH key pair is one vault entry. The private and public keys are protected
    // attachments named like the files on disk (id_ed25519 and id_ed25519.pub), the
    // layout KeePassXC's SSH agent also reads. The key passphrase is the entry password.
    public static class SshKey {
        public const string KindField="MessengerDock.Kind",Kind="ssh-key",FileField="MessengerDock.SshFile";
        public const int MaxFileBytes=65536;
        const string Begin="-----BEGIN OPENSSH PRIVATE KEY-----",End="-----END OPENSSH PRIVATE KEY-----"; // privacy-guard: allow (PEM header text, not a key)
        public static bool IsSshKey(PwEntry entry) {return entry!=null && entry.Strings.ReadSafe(KindField)==Kind;}

        public sealed class PublicKey {
            public string Type,Comment;
            public byte[] Blob;
            public string Line {get {return Type+" "+Convert.ToBase64String(Blob)+(String.IsNullOrEmpty(Comment)?"":" "+Comment);}}
            public string Fingerprint {get {using(var hash=SHA256.Create())return "SHA256:"+Convert.ToBase64String(hash.ComputeHash(Blob)).TrimEnd('=');}}
            public string Label {get {return SshKey.Label(Type,Blob);}}
        }
        // What the private key header reveals without its passphrase.
        public sealed class PrivateInfo {public byte[] PublicBlob;public bool Encrypted;public string Comment;}

        sealed class Reader {
            readonly byte[] data;int position;
            public Reader(byte[] data,int start=0){this.data=data;position=start;}
            public uint UInt(){if(position+4>data.Length)throw new FormatException();uint value=(uint)(data[position]<<24|data[position+1]<<16|data[position+2]<<8|data[position+3]);position+=4;return value;}
            public byte[] Bytes(){uint length=UInt();if(length>data.Length-position)throw new FormatException();var result=new byte[length];Buffer.BlockCopy(data,position,result,0,(int)length);position+=(int)length;return result;}
            public string Text(){return Encoding.UTF8.GetString(Bytes());}
        }

        public static bool LooksPrivate(string text) {
            if(String.IsNullOrEmpty(text))return false;
            return text.Contains("-----BEGIN ") && text.Contains("PRIVATE KEY-----") || text.TrimStart().StartsWith("PuTTY-User-Key-File-",StringComparison.Ordinal);
        }
        public static string NormalizePrivate(string text) {return text.Replace("\r\n","\n").Replace('\r','\n').Trim()+"\n";}

        public static PublicKey ParsePublic(string text) {
            if(String.IsNullOrWhiteSpace(text))return null;
            if(text.Contains(Ssh2Begin))return ParseSsh2(text);
            string line=text.Split('\n').Select(l=>l.Trim()).FirstOrDefault(l=>l.Length>0 && !l.StartsWith("#",StringComparison.Ordinal));
            if(line==null)return null;
            var parts=line.Split(new[]{' ','\t'},3,StringSplitOptions.RemoveEmptyEntries);
            if(parts.Length<2)return null;
            byte[] blob;
            try{blob=Convert.FromBase64String(parts[1]);if(new Reader(blob).Text()!=parts[0])return null;}
            catch(FormatException){return null;}
            return new PublicKey {Type=parts[0],Blob=blob,Comment=parts.Length>2?parts[2].Trim():""};
        }
        // RFC 4716 "SSH2" public keys, as PuTTYgen and some servers write them:
        // header lines (Comment: "...", possibly continued with a trailing backslash)
        // followed by the same key data OpenSSH puts on one line.
        const string Ssh2Begin="---- BEGIN SSH2 PUBLIC KEY ----",Ssh2End="---- END SSH2 PUBLIC KEY ----";
        static PublicKey ParseSsh2(string text) {
            int start=text.IndexOf(Ssh2Begin,StringComparison.Ordinal),end=text.IndexOf(Ssh2End,StringComparison.Ordinal);
            if(start<0 || end<start)return null;
            var lines=text.Substring(start+Ssh2Begin.Length,end-start-Ssh2Begin.Length).Split(new[]{'\r','\n'}).Select(l=>l.Trim()).Where(l=>l.Length>0).ToList();
            string comment="";var body=new StringBuilder();
            for(int i=0;i<lines.Count;i++) {
                string line=lines[i];
                int colon=line.IndexOf(':');
                if(colon>0 && colon<=64 && body.Length==0 && !line.Substring(0,colon).Contains(" ")) {
                    string value=line.Substring(colon+1).Trim();
                    while(value.EndsWith("\\",StringComparison.Ordinal) && i+1<lines.Count)value=value.Substring(0,value.Length-1)+lines[++i];
                    if(line.Substring(0,colon).Equals("Comment",StringComparison.OrdinalIgnoreCase))comment=value.Length>=2 && value[0]=='"' && value[value.Length-1]=='"'?value.Substring(1,value.Length-2):value;
                    continue;
                }
                body.Append(line);
            }
            try {
                var blob=Convert.FromBase64String(body.ToString());
                var key=FromBlob(blob,comment);return key.Type.Length>0 && key.Type.Length<64 && !key.Type.Contains(" ")?key:null;
            } catch(FormatException){return null;}
        }
        public static PublicKey FromBlob(byte[] blob,string comment) {return new PublicKey {Type=new Reader(blob).Text(),Blob=blob,Comment=comment??""};}

        // OpenSSH's own format keeps the public key in clear text ahead of the encrypted part,
        // so the pair can be checked and the .pub rebuilt even for passphrase-protected keys.
        public static PrivateInfo ReadPrivate(string text) {
            int start=text.IndexOf(Begin,StringComparison.Ordinal),end=text.IndexOf(End,StringComparison.Ordinal);
            if(start<0 || end<start)return null;
            byte[] data;
            try {data=Convert.FromBase64String(Regex.Replace(text.Substring(start+Begin.Length,end-start-Begin.Length),@"\s",""));}
            catch(FormatException){throw new ArgumentException("This private key is damaged: its contents aren't valid.");}
            try {
                var magic=Encoding.ASCII.GetBytes("openssh-key-v1\0");
                if(data.Length<magic.Length || !data.Take(magic.Length).SequenceEqual(magic))throw new FormatException();
                var reader=new Reader(data,magic.Length);
                string cipher=reader.Text();reader.Text();reader.Bytes();
                if(reader.UInt()!=1)throw new ArgumentException("This file holds several keys. Store one key pair per entry.");
                var info=new PrivateInfo {PublicBlob=reader.Bytes(),Encrypted=cipher!="none"};
                if(!info.Encrypted)info.Comment=ReadComment(reader.Bytes());
                return info;
            } catch(FormatException) {throw new ArgumentException("This private key is damaged or isn't an OpenSSH key.");}
            finally {Array.Clear(data,0,data.Length);}
        }
        static string ReadComment(byte[] section) {
            try {
                var reader=new Reader(section);reader.UInt();reader.UInt();
                string type=reader.Text();
                int fields=type=="ssh-ed25519"?2:type=="ssh-rsa"?6:type.StartsWith("ecdsa-sha2-",StringComparison.Ordinal)?3:-1;
                if(fields<0)return "";
                for(int i=0;i<fields;i++)reader.Bytes();
                return reader.Text();
            } catch(FormatException){return "";}
            finally {Array.Clear(section,0,section.Length);}
        }

        static string Label(string type,byte[] blob) {
            switch(type) {
                case "ssh-ed25519": return "ED25519";
                case "sk-ssh-ed25519@openssh.com": return "ED25519 security key";
                case "sk-ecdsa-sha2-nistp256@openssh.com": return "ECDSA security key";
                case "ecdsa-sha2-nistp256": return "ECDSA P-256";
                case "ecdsa-sha2-nistp384": return "ECDSA P-384";
                case "ecdsa-sha2-nistp521": return "ECDSA P-521";
                case "ssh-dss": return "DSA";
                case "ssh-rsa":
                    try {
                        var reader=new Reader(blob);reader.Text();reader.Bytes();var modulus=reader.Bytes();
                        int first=0;while(first<modulus.Length-1 && modulus[first]==0)first++;
                        int bits=(modulus.Length-first-1)*8;for(int top=modulus[first];top>0;top>>=1)bits++;
                        return "RSA "+bits;
                    } catch(FormatException){return "RSA";}
                default: return type;
            }
        }

        // Checks the pair and returns what is stored: the normalized private key and a public line.
        public static PublicKey Validate(ref string privateKey,ref string publicKey,out PrivateInfo info) {
            info=null;
            if(String.IsNullOrWhiteSpace(privateKey))throw new ArgumentException("Add the private key: import your key files, paste it, or generate a new key.");
            if(privateKey.Length>MaxFileBytes)throw new ArgumentException("That private key is too large to be an SSH key.");
            if(!LooksPrivate(privateKey))throw new ArgumentException("The private key should start with -----BEGIN OPENSSH PRIVATE KEY-----."); // privacy-guard: allow (PEM header text, not a key)
            privateKey=NormalizePrivate(privateKey);
            info=ReadPrivate(privateKey);
            PublicKey pair=null;
            if(!String.IsNullOrWhiteSpace(publicKey)) {
                pair=ParsePublic(publicKey);
                if(pair==null)throw new ArgumentException("The public key should look like: ssh-ed25519 AAAA... comment");
            }
            if(info!=null) {
                if(pair==null)pair=FromBlob(info.PublicBlob,info.Comment);
                else if(!pair.Blob.SequenceEqual(info.PublicBlob))throw new ArgumentException("This public key doesn't belong to the private key.");
            }
            publicKey=pair==null?"":pair.Line;
            return pair;
        }
        public static string SafeFileName(string name,string type) {
            name=(name??"").Trim();
            if(name.EndsWith(".pub",StringComparison.OrdinalIgnoreCase))name=name.Substring(0,name.Length-4);
            if(name.Length==0 || name.Length>64 || name.IndexOfAny(Path.GetInvalidFileNameChars())>=0 || name=="KeeAgent.settings")
                name=type=="ssh-rsa"?"id_rsa":type!=null && type.Contains("ecdsa")?"id_ecdsa":"id_ed25519";
            return name;
        }

        public static string ReadBinary(PwEntry entry,string name) {
            var binary=entry==null || String.IsNullOrEmpty(name)?null:entry.Binaries.Get(name);
            if(binary==null)return "";
            var bytes=binary.ReadData();
            try {return Encoding.UTF8.GetString(bytes);} finally {Array.Clear(bytes,0,bytes.Length);}
        }
        public static ProtectedBinary Protect(string text) {
            var bytes=Encoding.UTF8.GetBytes(text);
            try {return new ProtectedBinary(true,bytes);} finally {Array.Clear(bytes,0,bytes.Length);}
        }

        // OpenSSH refuses a private key that other accounts can read, so the file
        // gets an explicit owner-only ACL with inheritance removed.
        public static void WritePair(string privatePath,string privateKey,string publicLine) {
            var me=WindowsIdentity.GetCurrent().User;
            var security=new FileSecurity();
            security.SetAccessRuleProtection(true,false);
            security.SetOwner(me);
            security.AddAccessRule(new FileSystemAccessRule(me,FileSystemRights.FullControl,AccessControlType.Allow));
            string staging=privatePath+".saving-"+Guid.NewGuid().ToString("N");
            var bytes=Encoding.UTF8.GetBytes(NormalizePrivate(privateKey));
            try {
                using(var output=new FileStream(staging,FileMode.CreateNew,FileSystemRights.FullControl,FileShare.None,4096,FileOptions.WriteThrough,security))output.Write(bytes,0,bytes.Length);
                if(File.Exists(privatePath))File.Delete(privatePath);
                File.Move(staging,privatePath);
                File.SetAccessControl(privatePath,security);
            } finally {
                Array.Clear(bytes,0,bytes.Length);
                if(File.Exists(staging))File.Delete(staging);
            }
            if(!String.IsNullOrEmpty(publicLine))File.WriteAllText(privatePath+".pub",publicLine.Trim()+"\n",new UTF8Encoding(false));
        }

        static string Quote(string value) {
            if(value.Length>0 && value.IndexOfAny(new[]{' ','\t','"'})<0)return value;
            var result=new StringBuilder("\"");int slashes=0;
            foreach(char c in value) {
                if(c=='\\'){slashes++;continue;}
                if(c=='"'){result.Append('\\',slashes*2+1);result.Append('"');}
                else {result.Append('\\',slashes);result.Append(c);}
                slashes=0;
            }
            return result.Append('\\',slashes*2).Append('"').ToString();
        }
        static void Wipe(string path) {
            if(!File.Exists(path))return;
            try {var length=new FileInfo(path).Length;using(var output=new FileStream(path,FileMode.Open,FileAccess.Write,FileShare.None))output.Write(new byte[length],0,(int)length);}
            finally {File.Delete(path);}
        }
        // Windows ships OpenSSH's ssh-keygen. It writes into a private folder that
        // is overwritten and removed as soon as the keys are read into the vault.
        public static void Generate(string type,string comment,string passphrase,out string privateKey,out string publicKey) {
            string tool=Path.Combine(Environment.SystemDirectory,"OpenSSH","ssh-keygen.exe");
            if(!File.Exists(tool))throw new IOException("Windows OpenSSH isn't installed. Add \"OpenSSH Client\" in Settings, System, Optional features.");
            var me=WindowsIdentity.GetCurrent().User;
            var security=new DirectorySecurity();
            security.SetAccessRuleProtection(true,false);
            security.AddAccessRule(new FileSystemAccessRule(me,FileSystemRights.FullControl,InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
            string folder=Path.Combine(Path.GetTempPath(),"MessengerDock-keygen-"+Guid.NewGuid().ToString("N")),file=Path.Combine(folder,"key");
            Directory.CreateDirectory(folder,security);
            try {
                var start=new ProcessStartInfo(tool,String.Join(" ",new[]{"-q","-t",type=="rsa"?"rsa -b 4096":"ed25519 -a 100","-C",Quote(comment??""),"-N",Quote(passphrase??""),"-f",Quote(file)})) {
                    UseShellExecute=false,CreateNoWindow=true,RedirectStandardError=true,RedirectStandardOutput=true,RedirectStandardInput=true
                };
                using(var process=Process.Start(start)) {
                    process.StandardInput.Close();
                    var error=process.StandardError.ReadToEndAsync();process.StandardOutput.ReadToEnd();
                    if(!process.WaitForExit(60000)){try{process.Kill();}catch(InvalidOperationException){}throw new IOException("ssh-keygen didn't finish. Try again.");}
                    if(process.ExitCode!=0 || !File.Exists(file))throw new IOException("ssh-keygen couldn't create the key. "+error.Result.Trim());
                }
                privateKey=File.ReadAllText(file);publicKey=File.ReadAllText(file+".pub").Trim();
            } finally {
                try {Wipe(file);Wipe(file+".pub");}
                finally {if(Directory.Exists(folder))Directory.Delete(folder,true);}
            }
        }
    }

    public sealed partial class VaultStore {
        public PwEntry SaveSshKey(PwEntry original,string title,string privateKey,string publicKey,string fileName,string passphrase,string host,string notes,bool? favorite=null,string tags=null) {
            if(!IsOpen) throw new InvalidOperationException("Unlock your vault first.");
            if(String.IsNullOrWhiteSpace(title)) throw new ArgumentException("Give this SSH key a name.");
            SshKey.PrivateInfo info;
            var pair=SshKey.Validate(ref privateKey,ref publicKey,out info);
            fileName=SshKey.SafeFileName(fileName,pair==null?null:pair.Type);
            string normalizedTags=tags==null?null:String.Join("\n",NormalizeTags(tags));
            CheckDisk();
            var entry=new PwEntry(true,true);
            if(original!=null) { entry=original.CloneDeep(); entry.CreateBackup(database); }
            string previous=entry.Strings.ReadSafe(SshKey.FileField);
            if(previous.Length>0){entry.Binaries.Remove(previous);entry.Binaries.Remove(previous+".pub");}
            entry.Binaries.Remove(fileName);entry.Binaries.Remove(fileName+".pub");
            entry.Binaries.Set(fileName,SshKey.Protect(privateKey));
            if(publicKey.Length>0)entry.Binaries.Set(fileName+".pub",SshKey.Protect(publicKey+"\n"));
            entry.Strings.Set(PwDefs.TitleField,new ProtectedString(true,title.Trim()));
            entry.Strings.Set(PwDefs.UserNameField,new ProtectedString(true,pair==null?"":pair.Comment));
            entry.Strings.Set(PwDefs.PasswordField,new ProtectedString(true,passphrase??""));
            entry.Strings.Set(PwDefs.UrlField,new ProtectedString(true,(host??"").Trim()));
            entry.Strings.Set(PwDefs.NotesField,new ProtectedString(true,notes??""));
            entry.Strings.Set(SshKey.KindField,new ProtectedString(false,SshKey.Kind));
            entry.Strings.Set(SshKey.FileField,new ProtectedString(true,fileName));
            if(favorite.HasValue)entry.Strings.Set("MessengerDock.Favorite",new ProtectedString(true,favorite.Value?"1":"0"));
            if(normalizedTags!=null)entry.Strings.Set("MessengerDock.Tags",new ProtectedString(true,normalizedTags));
            entry.Touch(true);
            if(original==null) database.RootGroup.AddEntry(entry,true);
            else original.AssignProperties(entry,false,true,true);
            try { Save(); }
            catch { if(original==null) database.RootGroup.Entries.Remove(entry); else { Lock(); } throw; }
            return original ?? entry;
        }
    }

    public sealed partial class VaultControl {
        readonly TextBox publicKey=new TextBox(),privateKey=new TextBox(),passphrase=new TextBox();
        readonly Label sshSummary=new Label(),privateCover=new Label();
        Control[] loginRows,sshRows;
        Label siteCaption;
        VaultButton sshFilter,showPrivate,generateButton;
        ModernMenu keyTypeMenu;
        string sshFileName="";
        bool editingSsh,privateShown,derivingPublic;
        static string SshFolder {get {return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".ssh");}}

        void BuildSshFields(TableLayoutPanel fields) {
            var mono=new Font("Cascadia Mono",S(12),FontStyle.Regular,GraphicsUnit.Pixel);
            sshSummary.Dock=DockStyle.Fill;sshSummary.Height=S(40);sshSummary.Font=Face(8.5f);sshSummary.ForeColor=muted;sshSummary.AutoEllipsis=true;sshSummary.Padding=new Padding(S(2),S(4),0,0);sshSummary.Margin=new Padding(0,0,0,S(4));
            publicKey.AccessibleName="Public key";
            var publicFrame=Input(publicKey,false,true,()=>Copy(publicKey.Text),"Public key  /  safe to share");
            publicKey.Font=mono;publicKey.ScrollBars=ScrollBars.None;
            privateKey.AccessibleName="Private key";
            var privateFrame=Input(privateKey,false,true,()=>Copy(privateKey.Text),"Private key  /  never share");
            privateKey.Font=mono;privateKey.WordWrap=false;privateKey.ScrollBars=ScrollBars.None;
            foreach(var frame in new[]{publicFrame,privateFrame}){frame.MinimumSize=new Size(0,S(112));frame.Height=S(112);}
            privateCover.AutoSize=false;privateCover.ForeColor=muted;privateCover.BackColor=privateKey.BackColor;privateCover.Font=Face(9.5f);privateCover.Cursor=Cursors.Hand;privateFrame.Controls.Add(privateCover);
            privateCover.Click+=(s,e)=>{Touch();SetPrivateShown(true);privateKey.Focus();};
            Action placeCover=()=>privateCover.Bounds=privateKey.Bounds;privateFrame.Resize+=(s,e)=>placeCover();placeCover();
            var actions=new FlowLayoutPanel {Dock=DockStyle.Fill,AutoSize=true,WrapContents=true,BackColor=surface,Margin=new Padding(0,0,0,S(8))};
            var import=Button("Import key files",ImportSshFiles,false,162,"import");
            generateButton=Button("Generate new key",ShowKeyTypeMenu,false,170,"refresh");generateButton.ForeColor=Chrome.Color("#e58b6d");
            showPrivate=Button("Show private key",()=>SetPrivateShown(!privateShown),false,172,"eye");
            var export=Button("Save to .ssh folder",ExportSshKey,false,176,"export");
            foreach(var button in new[]{import,generateButton,showPrivate,export}){button.Secondary=true;button.Height=S(32);actions.Controls.Add(button);}
            tips.SetToolTip(import,"Choose your private key; its .pub file next to it is picked up automatically.");
            tips.SetToolTip(export,"Write the pair to disk with a private-key file only your Windows account can read.");
            passphrase.AccessibleName="Key passphrase";
            var passphraseFrame=Input(passphrase,false,false,()=>Copy(passphrase.Text),"Key passphrase  /  leave empty if the key has none");
            passphrase.UseSystemPasswordChar=true;passphrase.Font=new Font("Cascadia Mono",S(13),FontStyle.Regular,GraphicsUnit.Pixel);
            sshRows=new Control[]{sshSummary,publicFrame,privateFrame,actions,passphraseFrame};
            foreach(var row in sshRows){row.Visible=false;fields.Controls.Add(row);}
            keyTypeMenu=new ModernMenu();
            keyTypeMenu.Items.Add("Ed25519 (recommended)",null,(s,e)=>GenerateSsh("ed25519"));
            keyTypeMenu.Items.Add("RSA 4096 (for older servers)",null,(s,e)=>GenerateSsh("rsa"));
            publicKey.TextChanged+=(s,e)=>{
                if(publicKey.Text.Contains("BEGIN SSH2 PUBLIC KEY")){var parsed=SshKey.ParsePublic(publicKey.Text);if(parsed!=null){publicKey.Text=parsed.Line;return;}}
                UpdateSshSummary();
            };
            privateKey.TextChanged+=(s,e)=>{DerivePublicKey();UpdateSshSummary();};
            SetPrivateShown(false);
        }
        // Login-only rows are known once the rest of the editor exists.
        void FinishSshFields() {
            loginRows=new Control[]{username.Parent,password.Parent,strength,generatePassword,healthDetail};
            siteCaption=url.Parent.Controls.OfType<Label>().First();
        }
        void SetPrivateShown(bool shown) {
            privateShown=shown;privateKey.Visible=shown;privateCover.Visible=!shown;
            if(showPrivate!=null){showPrivate.Text=shown?"Hide private key":"Show private key";showPrivate.Icon=shown?"eye-off":"eye";showPrivate.Invalidate();}
            UpdatePrivateCover();
        }
        void UpdatePrivateCover() {
            privateCover.Text=privateKey.TextLength==0?"No private key yet. Import, generate, or click here to paste one.":"Hidden. Click here or use Show private key to view it.";
        }
        void DerivePublicKey() {
            if(derivingPublic || loading || publicKey.TextLength>0 || privateKey.TextLength==0)return;
            try {
                var info=SshKey.ReadPrivate(privateKey.Text);
                if(info!=null){derivingPublic=true;try{publicKey.Text=SshKey.FromBlob(info.PublicBlob,info.Comment).Line;}finally{derivingPublic=false;}}
            } catch(ArgumentException){}
        }
        void UpdateSshSummary() {
            UpdatePrivateCover();
            if(!editingSsh)return;
            string summary,warning=null;
            try {
                string priv=privateKey.Text,pub=publicKey.Text;SshKey.PrivateInfo info=null;
                var parsed=SshKey.ParsePublic(pub);
                if(priv.Trim().Length>0) {
                    if(!SshKey.LooksPrivate(priv))warning="The private key should start with -----BEGIN OPENSSH PRIVATE KEY-----."; // privacy-guard: allow (PEM header text, not a key)
                    else info=SshKey.ReadPrivate(priv);
                }
                if(pub.Trim().Length>0 && parsed==null)warning="The public key should look like: ssh-ed25519 AAAA... comment";
                if(parsed==null && info!=null)parsed=SshKey.FromBlob(info.PublicBlob,info.Comment);
                if(parsed!=null && info!=null && !parsed.Blob.SequenceEqual(info.PublicBlob))warning="This public key doesn't belong to the private key.";
                if(parsed==null)summary=priv.Trim().Length==0?"Import your key files, paste them below, or generate a new key.":"Private key added. Paste its public key too.";
                else summary=parsed.Label+"   "+parsed.Fingerprint+(parsed.Comment.Length>0?"   "+parsed.Comment:"")+"\n"+(info==null?(priv.Trim().Length==0?"Public key only. Add the private key to save.":"Key format: "+FirstLine(priv)):info.Encrypted?"Protected by its passphrase":"No passphrase on this key");
            } catch(ArgumentException error){summary="";warning=error.Message;}
            sshSummary.Text=warning??summary;sshSummary.ForeColor=warning==null?muted:Chrome.Color("#d9a657");
        }
        static string FirstLine(string text) {var line=text.Trim().Split('\n')[0].Trim().Trim('-').Trim();return line.Length>48?line.Substring(0,48):line;}
        void LoadSsh(PwEntry entry) {
            editingSsh=entry!=null?SshKey.IsSshKey(entry):activeFilter=="ssh";
            sshFileName=SshKey.IsSshKey(entry)?entry.Strings.ReadSafe(SshKey.FileField):"";
            privateKey.Text=SshKey.IsSshKey(entry)?SshKey.ReadBinary(entry,sshFileName):"";
            publicKey.Text=SshKey.IsSshKey(entry)?SshKey.ReadBinary(entry,sshFileName+".pub").Trim():"";
            passphrase.Text=SshKey.IsSshKey(entry)?entry.Strings.ReadSafe(PwDefs.PasswordField):"";
            SetPrivateShown(false);UpdateSshSummary();
        }
        void ApplyKind(bool emptyHealth) {
            if(loginRows==null || emptyHealth)return;
            foreach(var row in loginRows)row.Visible=!editingSsh;
            foreach(var row in sshRows)row.Visible=editingSsh;
            siteCaption.Text=editingSsh?"Host or service":"Website";url.AccessibleName=siteCaption.Text;
            detailSubtitle.Text=editingSsh?"SSH key  \u00b7  Personal vault":"Login  \u00b7  Personal vault";
        }
        void ShowKeyTypeMenu() {Touch();keyTypeMenu.Show(generateButton,new Point(0,generateButton.Height));}
        bool ReplaceKey(string question) {
            return privateKey.Text.Trim().Length==0 || MessageBox.Show(FindForm(),question,"Replace SSH key",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)==DialogResult.OK;
        }
        void ImportSshFiles() {
            Touch();
            using(var picker=new OpenFileDialog {Title="Choose your SSH private key (and .pub)",Multiselect=true,Filter="SSH key files|*.*",InitialDirectory=Directory.Exists(SshFolder)?SshFolder:""}) {
                if(picker.ShowDialog(FindForm())!=DialogResult.OK)return;
                try {
                    string priv,pub,name;ReadKeyFiles(picker.FileNames,out priv,out pub,out name);
                    if(!ReplaceKey("Replace the key in this entry with "+name+"?"))return;
                    FillKey(priv,pub,name);
                } catch(Exception error){Error(error);}
            }
        }
        // Reads a private key and its public key from the chosen or dropped files. Either
        // half alone is enough to find the other when it sits next to it on disk.
        static void ReadKeyFiles(IEnumerable<string> chosen,out string priv,out string pub,out string name) {
            var files=chosen.ToList();
            foreach(string file in files.ToArray()) {
                bool isPub=file.EndsWith(".pub",StringComparison.OrdinalIgnoreCase);
                string partner=isPub?file.Substring(0,file.Length-4):file+".pub";
                if(File.Exists(partner) && !files.Contains(partner,StringComparer.OrdinalIgnoreCase))files.Add(partner);
            }
            priv=null;pub=null;name=null;
            foreach(string file in files) {
                if(new FileInfo(file).Length>SshKey.MaxFileBytes)throw new IOException(Path.GetFileName(file)+" is too large to be an SSH key.");
                string content=File.ReadAllText(file);
                if(SshKey.LooksPrivate(content)){if(priv!=null)throw new IOException("Add one private key at a time.");priv=content;name=Path.GetFileName(file);}
                else if(SshKey.ParsePublic(content)!=null){if(pub!=null)throw new IOException("Add one public key at a time.");pub=content.Trim();if(name==null)name=Path.GetFileNameWithoutExtension(file);}
                else throw new IOException(Path.GetFileName(file)+" isn't an SSH key file.");
            }
            if(priv==null)throw new IOException("The private key is needed too, such as id_ed25519 without .pub.");
        }
        void FillKey(string priv,string pub,string name) {
            publicKey.Text=pub??"";privateKey.Text=priv;sshFileName=name;
            if(title.Text.Trim().Length==0)title.Text=name;
            SetNotice("Added "+name+". Save to keep it in your vault.");
        }

        // Drag and drop: key files dropped anywhere on the Passwords tab open as a new SSH key.
        Panel dropCover;
        string dropText="";
        bool dropAllowed;
        void BuildDropTarget() {
            dropCover=new Panel {Dock=DockStyle.Fill,BackColor=surface,Visible=false,AllowDrop=true};
            dropCover.Paint+=(sender,e)=>{
                var g=e.Graphics;g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                var box=new RectangleF(S(16),S(16),dropCover.Width-S(33),dropCover.Height-S(33));
                using(var pen=new Pen(dropAllowed?Chrome.Color("#d97757"):muted,S(2)){DashStyle=System.Drawing.Drawing2D.DashStyle.Dash})
                using(var shape=Chrome.Round(box,S(12)))g.DrawPath(pen,shape);
                int glyph=S(40);VaultGlyph.Draw(g,dropAllowed?"terminal":"lock",new Rectangle((dropCover.Width-glyph)/2,dropCover.Height/2-S(64),glyph,glyph),dropAllowed?Chrome.Color("#d97757"):muted);
                using(var font=Face(15,true))TextRenderer.DrawText(g,dropText,font,new Rectangle(S(32),dropCover.Height/2-S(12),dropCover.Width-S(64),S(40)),text,TextFormatFlags.HorizontalCenter|TextFormatFlags.EndEllipsis);
                using(var font=Face(9.5f))TextRenderer.DrawText(g,dropAllowed?"Saved to your vault right away. The .pub comes along.":"Then drop your key files again.",font,new Rectangle(S(32),dropCover.Height/2+S(30),dropCover.Width-S(64),S(28)),muted,TextFormatFlags.HorizontalCenter);
            };
            dropCover.DragOver+=(sender,e)=>e.Effect=dropAllowed?DragDropEffects.Copy:DragDropEffects.None;
            dropCover.DragLeave+=(sender,e)=>HideDrop();
            dropCover.DragDrop+=(sender,e)=>{
                var files=DroppedFiles(e.Data);HideDrop();
                if(files!=null && dropAllowed)BeginInvoke((Action)(()=>DropSshFiles(files)));
            };
            Controls.Add(dropCover);
            HookDrop(this);
        }
        void HookDrop(Control control) {
            if(control==dropCover)return;
            control.AllowDrop=true;control.DragEnter+=(sender,e)=>ShowDrop(e);
            foreach(Control child in control.Controls)HookDrop(child);
        }
        static string[] DroppedFiles(IDataObject data) {
            if(data==null || !data.GetDataPresent(DataFormats.FileDrop))return null;
            var files=data.GetData(DataFormats.FileDrop) as string[];
            if(files==null || files.Length==0 || files.Length>64 || !files.All(f=>File.Exists(f)||Directory.Exists(f)))return null;
            return files;
        }
        void ShowDrop(DragEventArgs e) {
            var files=DroppedFiles(e.Data);
            if(files==null){e.Effect=DragDropEffects.None;return;}
            dropAllowed=store.IsOpen && workspace.Visible;
            var keys=files.Where(f=>File.Exists(f)).Select(f=>Path.GetFileName(f)).Select(n=>n.EndsWith(".pub",StringComparison.OrdinalIgnoreCase)?n.Substring(0,n.Length-4):n).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
            dropText=!dropAllowed?"Unlock your vault first":keys.Count==1&&files.Length<=2?"Drop to add "+keys[0]+" to SSH keys":"Drop to add these SSH keys";
            e.Effect=dropAllowed?DragDropEffects.Copy:DragDropEffects.None;
            dropCover.Visible=true;dropCover.BringToFront();dropCover.Invalidate();
        }
        void HideDrop() {dropCover.Visible=false;}
        // Saves every key pair in the dropped files or folders straight into the vault.
        // Keys already in the vault are skipped, and other files (config, known_hosts) ignored.
        void DropSshFiles(string[] dropped) {
            Touch();
            try {
                var pairs=CollectKeyPairs(dropped);
                var known=new HashSet<string>(store.Entries.Where(SshKey.IsSshKey).Select(StoredFingerprint).Where(f=>f!=null));
                var added=new List<string>();var skipped=new List<string>();var failed=new List<string>();PwEntry last=null;
                foreach(var pair in pairs) {
                    try {
                        string priv=pair.Item2,pub=pair.Item3;SshKey.PrivateInfo info;
                        var key=SshKey.Validate(ref priv,ref pub,out info);
                        if(key!=null && known.Contains(key.Fingerprint)){skipped.Add(pair.Item1);continue;}
                        last=store.SaveSshKey(null,pair.Item1,pair.Item2,pair.Item3,pair.Item1,"","","");
                        if(key!=null)known.Add(key.Fingerprint);added.Add(pair.Item1);
                    } catch(ArgumentException error){failed.Add(pair.Item1+": "+error.Message);} catch(FormatException){failed.Add(pair.Item1+": damaged key file");}
                }
                if(last!=null && !dirty){activeFilter="ssh";RefreshEntries(last);LoadEntry(last);}
                else RefreshEntries(editing);
                var parts=new List<string>();
                if(added.Count>0)parts.Add("Saved "+String.Join(", ",added));
                if(skipped.Count>0)parts.Add("Already in your vault: "+String.Join(", ",skipped));
                if(failed.Count>0)parts.Add("Not added: "+String.Join("; ",failed));
                if(added.Count==0 && failed.Count>0){notice.ForeColor=Chrome.Color("#e06c6c");notice.Text=String.Join("   ",parts);}
                else SetNotice(String.Join("   ",parts));
            } catch(Exception error){Error(error);}
        }
        static string StoredFingerprint(PwEntry entry) {
            string file=entry.Strings.ReadSafe(SshKey.FileField);
            var key=SshKey.ParsePublic(SshKey.ReadBinary(entry,file+".pub")??"");
            if(key==null){try{var info=SshKey.ReadPrivate(SshKey.ReadBinary(entry,file)??"");key=SshKey.FromBlob(info.PublicBlob,"");}catch(Exception){}}
            return key==null?null:key.Fingerprint;
        }
        // Finds the key pairs in the dropped items: each private key with the .pub of the same name.
        static List<Tuple<string,string,string>> CollectKeyPairs(IEnumerable<string> dropped) {
            var files=new List<string>();
            foreach(string item in dropped) {
                if(Directory.Exists(item)){files.AddRange(Directory.GetFiles(item));continue;}
                files.Add(item);
                bool isPub=item.EndsWith(".pub",StringComparison.OrdinalIgnoreCase);
                string partner=isPub?item.Substring(0,item.Length-4):item+".pub";
                if(File.Exists(partner))files.Add(partner);
                if(item.EndsWith(".ppk",StringComparison.OrdinalIgnoreCase) && File.Exists(Path.ChangeExtension(item,".pub")))files.Add(Path.ChangeExtension(item,".pub"));
                if(isPub && File.Exists(partner+".ppk"))files.Add(partner+".ppk");
            }
            var privates=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            var publics=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            foreach(string file in files.Distinct(StringComparer.OrdinalIgnoreCase)) {
                string content;
                try {if(new FileInfo(file).Length>SshKey.MaxFileBytes)continue;content=File.ReadAllText(file);}
                catch(IOException){continue;} catch(UnauthorizedAccessException){continue;}
                string name=Path.GetFileName(file);
                if(SshKey.LooksPrivate(content))privates[name]=content;
                else if(name.EndsWith(".pub",StringComparison.OrdinalIgnoreCase) && SshKey.ParsePublic(content)!=null)publics[name.Substring(0,name.Length-4)]=content.Trim();
            }
            if(privates.Count==0)throw new IOException(publics.Count>0?"Drop the private key too, such as id_ed25519 without .pub.":"No SSH keys found in what you dropped.");
            return privates.OrderBy(p=>p.Key,StringComparer.OrdinalIgnoreCase).Select(p=>{string pub;if(!publics.TryGetValue(p.Key,out pub))publics.TryGetValue(Path.GetFileNameWithoutExtension(p.Key),out pub);return Tuple.Create(p.Key,p.Value,pub);}).ToList();
        }
        void GenerateSsh(string type) {
            Touch();
            if(!ReplaceKey("Replace the key in this entry with a newly generated one?"))return;
            UseWaitCursor=true;
            try {
                string priv,pub;
                SshKey.Generate(type,Environment.UserName+"@"+Environment.MachineName,passphrase.Text,out priv,out pub);
                publicKey.Text=pub;privateKey.Text=priv;sshFileName=type=="rsa"?"id_rsa":"id_ed25519";
                if(title.Text.Trim().Length==0)title.Text=type=="rsa"?"RSA key":"Ed25519 key";
                SetNotice("New key generated"+(passphrase.TextLength>0?" with your passphrase":"")+". Save it, then add the public key to the server.");
            } catch(Exception error){Error(error);}
            finally {UseWaitCursor=false;}
        }
        void ExportSshKey() {
            Touch();
            try {
                string priv=privateKey.Text,pub=publicKey.Text;SshKey.PrivateInfo info;
                var pair=SshKey.Validate(ref priv,ref pub,out info);
                Directory.CreateDirectory(SshFolder);
                using(var picker=new SaveFileDialog {Title="Save SSH key pair",FileName=SshKey.SafeFileName(sshFileName,pair==null?null:pair.Type),InitialDirectory=SshFolder,Filter="Private key file|*.*",OverwritePrompt=true,AddExtension=false}) {
                    if(picker.ShowDialog(FindForm())!=DialogResult.OK)return;
                    string path=picker.FileName;
                    if(path.EndsWith(".pub",StringComparison.OrdinalIgnoreCase)){Error(new IOException("Choose the private key name, without .pub. The .pub file is written next to it."));return;}
                    if(pub.Length>0 && File.Exists(path+".pub") && !File.Exists(path) && MessageBox.Show(FindForm(),Path.GetFileName(path)+".pub already exists. Replace it?","Save SSH key pair",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
                    SshKey.WritePair(path,priv,pub);
                    SetNotice("Saved "+Path.GetFileName(path)+(pub.Length>0?" and its .pub":"")+". Only your Windows account can read the private key.");
                }
            } catch(Exception error){Error(error);}
        }
    }
}
