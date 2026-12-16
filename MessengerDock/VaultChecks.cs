using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Windows.Forms;
using KeePassLib;
using MessengerDock;

// Synthetic credentials only. The user's real vault is never read or written.
static class VaultChecks {
    static void Assert(bool value,string message) {if(!value)throw new Exception(message);}
    static void Reject(Action action,string message) {bool rejected=false;try{action();}catch{rejected=true;}Assert(rejected,message);}
    static object Field(object obj,string name) {return obj.GetType().GetField(name,BindingFlags.Instance|BindingFlags.NonPublic).GetValue(obj);}
    static void Call(object obj,string name,params object[] args) {obj.GetType().GetMethod(name,BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic).Invoke(obj,args);}
    [STAThread] static void Main() {
        Native.SetProcessDpiAwarenessContext(new IntPtr(-4)); Application.EnableVisualStyles();
        string directory=System.IO.Path.Combine(System.IO.Path.GetTempPath(),"MessengerDock-vault-check-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory); string path=System.IO.Path.Combine(directory,"test.kdbx"),backup=System.IO.Path.Combine(directory,"backup.kdbx");
        const string master="Synthetic master password 947!",changedMaster="New synthetic master password 316!";
        const string secret="TEST-ONLY-password-Not-A-Real-Credential-482!",name="Synthetic private site 482",user="synthetic@example.invalid",note="Synthetic confidential note 482";
        try {
            using(var vault=new VaultStore(path)) {
                Reject(()=>vault.Create("short"),"Weak new master password was accepted");
                vault.Create(master);Assert(vault.IsOpen && File.Exists(path),"Vault was not created");
                Reject(()=>vault.Create(master),"An existing vault can be silently replaced");
                var entry=vault.SaveEntry(null,name,user,secret,"https://example.invalid",note);
                Assert(vault.Entries.Count()==1,"Login not saved");
                byte[] bytes=File.ReadAllBytes(path);
                Assert(bytes.Take(8).SequenceEqual(new byte[]{3,217,162,154,103,251,75,181}),"Vault is not a KDBX file");
                string raw=Encoding.UTF8.GetString(bytes);
                foreach(string privateValue in new[]{master,name,user,secret,note})Assert(!raw.Contains(privateValue),"Vault leaked plaintext field to disk");
                var db=(PwDatabase)Field(vault,"database");
                Assert(db.KdfParameters.KdfUuid.Equals(new KeePassLib.Cryptography.KeyDerivation.Argon2Kdf(KeePassLib.Cryptography.KeyDerivation.Argon2Type.ID).Uuid),"New vault is not using Argon2id");
                Assert(db.KdfParameters.GetUInt64("M",0)==64UL*1024*1024 && db.KdfParameters.GetUInt64("I",0)==3,"KDF strength parameters changed");
                vault.Lock();Assert(!vault.IsOpen && !vault.Entries.Any(),"Lock did not clear open entries");
                Reject(()=>vault.Open("Wrong master password 947!"),"Wrong master password was accepted");
                Assert(!vault.IsOpen,"Failed unlock left a database open");
                vault.Open(master);entry=vault.Entries.Single();Assert(entry.Strings.ReadSafe(PwDefs.PasswordField)==secret,"Password did not survive encrypted save/reopen");
                Assert(entry.Strings.ReadSafe(PwDefs.NotesField)==note,"Notes did not survive encrypted save/reopen");
                vault.SaveEntry(entry,name+" edited",user,secret+"2","",note);
                Assert(entry.History.UCount>0,"Editing lost encrypted entry history");
                vault.Backup(backup);Assert(File.Exists(path+".bak") && File.Exists(backup),"Encrypted backups missing");
                Reject(()=>vault.Backup(path),"Backup can overwrite current database");
                using(var copy=new VaultStore(backup)){copy.Open(master);Assert(copy.Entries.Single().Strings.ReadSafe(PwDefs.PasswordField)==secret+"2","Encrypted backup cannot be opened independently");}
                vault.ChangeMaster(changedMaster);vault.Lock();Reject(()=>vault.Open(master),"Old master password still opens changed vault");vault.Open(changedMaster);
                vault.Delete(vault.Entries.Single());vault.Lock();vault.Open(changedMaster);Assert(!vault.Entries.Any(),"Deleted login reappeared");
                vault.SaveEntry(null,name,user,secret,"","");
                string setAside=vault.Reset();
                Assert(!vault.IsOpen && !File.Exists(path) && !File.Exists(path+".bak"),"Reset left the old vault in place");
                Assert(File.Exists(setAside) && File.Exists(setAside+".bak"),"Reset did not set the old vault aside");
                vault.Create(master);Assert(!vault.Entries.Any(),"Reset vault still shows old logins");
                vault.Lock();Reject(()=>vault.Open(changedMaster),"Old master password opens the reset vault");vault.Open(master);
                using(var old=new VaultStore(setAside)){old.Open(changedMaster);Assert(old.Entries.Count()==1,"Set-aside vault was damaged by reset");}
                File.AppendAllText(path,"changed");Reject(()=>vault.SaveEntry(null,"New","","secret","",""),"External vault change can be overwritten");
            }
            string organizationPath=System.IO.Path.Combine(directory,"organization.kdbx");
            using(var organized=new VaultStore(organizationPath)) {
                organized.Create(master);
                var first=organized.SaveEntry(null,"Weak synthetic account","","password123","","",true,"PrivateTagTEST482, Work, work");
                var duplicate=organized.SaveEntry(null,"Reused synthetic account","","password123","","",false,"Personal");
                var strong=organized.SaveEntry(null,"Generated synthetic account","",VaultStore.Generate(32),"","",false,"");
                var missing=organized.SaveEntry(null,"Missing synthetic account","","","","",false,"");
                var health=VaultHealth.Analyze(organized.Entries);
                Assert((health[first]&VaultIssue.Weak)!=0 && (health[first]&VaultIssue.Reused)!=0,"Weak or reused passwords were missed");
                Assert((health[duplicate]&VaultIssue.Reused)!=0,"Reuse was not reported on both accounts");
                Assert(health[strong]==VaultIssue.None && health[missing]==VaultIssue.Missing,"Health checks misclassified missing or generated passwords");
                Assert(VaultStore.Tags(first).Length==2 && VaultStore.IsFavorite(first),"Favorite or tag normalization failed");
                Assert(first.Strings.Get("MessengerDock.Tags").IsProtected && first.Strings.Get("MessengerDock.Favorite").IsProtected,"Organization metadata is not memory-protected");
                Assert(!Encoding.UTF8.GetString(File.ReadAllBytes(organizationPath)).Contains("PrivateTagTEST482"),"Tags leaked as plaintext on disk");
                organized.SaveEntry(first,"Edited synthetic account","","password123","","");
                Assert(VaultStore.IsFavorite(first) && VaultStore.Tags(first).Length==2,"An edit dropped existing organization metadata");
                organized.Lock();organized.Open(master);first=organized.Entries.Single(e=>e.Strings.ReadSafe(PwDefs.TitleField)=="Edited synthetic account");
                Assert(VaultStore.IsFavorite(first) && VaultStore.Tags(first).Contains("PrivateTagTEST482"),"Organization metadata did not survive reopen");
                organized.SaveEntry(first,"Edited synthetic account","","password123","","",false,"");
                Assert(!VaultStore.IsFavorite(first) && VaultStore.Tags(first).Length==0,"Favorite and tags cannot be removed");
                Reject(()=>organized.SaveEntry(first,"Invalid synthetic tags","","password123","","",true,new string('x',49)),"Oversized tags were accepted");
                Assert(!VaultStore.IsFavorite(first),"Invalid tags partially modified the saved entry");
            }
            // SSH key pairs: throwaway keys from Windows OpenSSH, compared with its own fingerprints.
            string lockedPrivate,lockedPublic,plainPrivate,plainPublic,otherPrivate,otherPublic,rsaPrivate,rsaPublic;
            const string keyPassphrase="Synthetic key passphrase 551!";
            SshKey.Generate("ed25519","synthetic-locked@example.invalid",keyPassphrase,out lockedPrivate,out lockedPublic);
            SshKey.Generate("ed25519","synthetic-plain@example.invalid","",out plainPrivate,out plainPublic);
            SshKey.Generate("ed25519","synthetic-other@example.invalid","",out otherPrivate,out otherPublic);
            SshKey.Generate("rsa","synthetic-rsa@example.invalid","",out rsaPrivate,out rsaPublic);
            Assert(!Directory.GetDirectories(System.IO.Path.GetTempPath(),"MessengerDock-keygen-*").Any(),"Key generation left key files in a temporary folder");
            var lockedInfo=SshKey.ReadPrivate(lockedPrivate);var plainInfo=SshKey.ReadPrivate(plainPrivate);
            Assert(lockedInfo.Encrypted && !plainInfo.Encrypted,"Passphrase protection was misread");
            Assert(SshKey.FromBlob(lockedInfo.PublicBlob,"").Blob.SequenceEqual(SshKey.ParsePublic(lockedPublic).Blob),"Public key not recovered from an encrypted private key");
            Assert(plainInfo.Comment=="synthetic-plain@example.invalid","Key comment not read from an unencrypted private key");
            Assert(SshKey.ParsePublic(rsaPublic).Label=="RSA 4096" && SshKey.ParsePublic(plainPublic).Label=="ED25519","Key type or size mislabeled");
            string exported=System.IO.Path.Combine(directory,"id_synthetic");
            SshKey.WritePair(exported,plainPrivate,plainPublic);
            var keygen=new System.Diagnostics.ProcessStartInfo(System.IO.Path.Combine(Environment.SystemDirectory,"OpenSSH","ssh-keygen.exe"),"-l -f \""+exported+"\"") {UseShellExecute=false,RedirectStandardOutput=true,CreateNoWindow=true};
            string listed;using(var process=System.Diagnostics.Process.Start(keygen)){listed=process.StandardOutput.ReadToEnd();process.WaitForExit();}
            Assert(listed.Contains(SshKey.ParsePublic(plainPublic).Fingerprint+" "),"Fingerprint differs from ssh-keygen: "+listed);
            var acl=File.GetAccessControl(exported).GetAccessRules(true,true,typeof(System.Security.Principal.SecurityIdentifier));
            Assert(File.GetAccessControl(exported).AreAccessRulesProtected && acl.Count==1 && ((System.Security.AccessControl.FileSystemAccessRule)acl[0]).IdentityReference.Equals(System.Security.Principal.WindowsIdentity.GetCurrent().User),"Exported private key is readable by other accounts");
            Assert(File.ReadAllText(exported+".pub").Trim()==plainPublic.Trim() && !File.ReadAllText(exported).Contains("\r"),"Exported pair changed on disk");
            string sshPath=System.IO.Path.Combine(directory,"ssh.kdbx");
            using(var keys=new VaultStore(sshPath)) {
                keys.Create(master);
                keys.SaveEntry(null,"Synthetic login","","password123","","");
                var key=keys.SaveSshKey(null,"Synthetic SSH key",lockedPrivate.Replace("\n","\r\n"),"","id_synthetic",keyPassphrase,"git.example.invalid","",true,"Servers");
                Assert(SshKey.IsSshKey(key) && key.Binaries.Get("id_synthetic").IsProtected && key.Binaries.Get("id_synthetic.pub")!=null,"SSH key pair not stored as protected attachments");
                Assert(SshKey.ParsePublic(SshKey.ReadBinary(key,"id_synthetic.pub")).Blob.SequenceEqual(lockedInfo.PublicBlob),"Missing .pub was not rebuilt from the private key");
                string raw=Encoding.UTF8.GetString(File.ReadAllBytes(sshPath));
                Assert(!raw.Contains("OPENSSH PRIVATE KEY") && !raw.Contains(lockedPublic.Split(' ')[1].Substring(0,40)) && !raw.Contains(keyPassphrase),"SSH key material leaked as plaintext on disk");
                keys.Lock();keys.Open(master);key=keys.Entries.Single(SshKey.IsSshKey);
                Assert(SshKey.ReadBinary(key,"id_synthetic")==SshKey.NormalizePrivate(lockedPrivate) && key.Strings.ReadSafe(PwDefs.PasswordField)==keyPassphrase,"SSH key did not survive encrypted save/reopen");
                Assert(!VaultHealth.Analyze(keys.Entries.Where(e=>!SshKey.IsSshKey(e))).Keys.Any(SshKey.IsSshKey),"Password health reviews SSH keys");
                keys.SaveSshKey(key,"Synthetic SSH key","\n"+plainPrivate,plainPublic,"id_renamed","","git.example.invalid","");
                Assert(key.Binaries.Get("id_synthetic")==null && key.Binaries.Get("id_renamed")!=null && key.History.UCount>0,"Replacing a key left the old attachment or lost history");
                Reject(()=>keys.SaveSshKey(key,"Synthetic SSH key",plainPrivate,otherPublic,"id_renamed","","",""),"A public key from another pair was accepted");
                Assert(SshKey.ParsePublic(SshKey.ReadBinary(key,"id_renamed.pub")).Blob.SequenceEqual(plainInfo.PublicBlob),"A rejected save changed the stored key");
                Reject(()=>keys.SaveSshKey(null,"Broken","not a private key","","","","",""),"Text that isn't a private key was accepted");
                Reject(()=>keys.SaveSshKey(null,"Broken",plainPrivate,"ssh-ed25519 not-base64","","","",""),"A malformed public key was accepted");
                Reject(()=>keys.SaveSshKey(null,"",plainPrivate,"","","","",""),"An SSH key without a name was accepted");
                var rsaParsed=SshKey.ParsePublic(rsaPublic);string rsaBase64=Convert.ToBase64String(rsaParsed.Blob);
                var ssh2=new StringBuilder("---- BEGIN SSH2 PUBLIC KEY ----\r\nComment: \"rsa-key-synthetic \\\r\nwrapped\"\r\nx-other: ignored\r\n");
                for(int at=0;at<rsaBase64.Length;at+=64)ssh2.Append(rsaBase64.Substring(at,Math.Min(64,rsaBase64.Length-at))).Append("\r\n");
                ssh2.Append("---- END SSH2 PUBLIC KEY ----\r\n");
                var fromSsh2=SshKey.ParsePublic(ssh2.ToString());
                Assert(fromSsh2!=null && fromSsh2.Blob.SequenceEqual(rsaParsed.Blob) && fromSsh2.Type=="ssh-rsa" && fromSsh2.Comment=="rsa-key-synthetic wrapped","SSH2 public key format wasn't read");
                Assert(fromSsh2.Line=="ssh-rsa "+rsaBase64+" rsa-key-synthetic wrapped","SSH2 public key didn't convert to the OpenSSH line");
                Assert(SshKey.ParsePublic("---- BEGIN SSH2 PUBLIC KEY ----\nnot base64!\n---- END SSH2 PUBLIC KEY ----")==null,"A damaged SSH2 public key was accepted");
                var ssh2Entry=keys.SaveSshKey(null,"SSH2 synthetic",rsaPrivate,ssh2.ToString(),"id_ssh2","","","");
                Assert(SshKey.ReadBinary(ssh2Entry,"id_ssh2.pub").Trim()==fromSsh2.Line,"SSH2 public key wasn't stored in OpenSSH form");
                Reject(()=>keys.SaveSshKey(null,"SSH2 mismatch",plainPrivate,ssh2.ToString(),"id_bad","","",""),"An SSH2 public key from another pair was accepted");
                keys.Delete(ssh2Entry);
                Assert(keys.Entries.Count()==2,"Rejected SSH keys were partially saved");
            }
            // Authenticated KDBX integrity must reject a corrupted encrypted file.
            var corrupt=File.ReadAllBytes(backup);corrupt[corrupt.Length/2]^=0x5a;string corruptPath=System.IO.Path.Combine(directory,"corrupt.kdbx");File.WriteAllBytes(corruptPath,corrupt);
            using(var broken=new VaultStore(corruptPath))Reject(()=>broken.Open(master),"Corrupted vault was accepted");
            var clipboard=VaultControl.ProtectedClipboardData("synthetic test only");
            Assert(clipboard.GetText(TextDataFormat.UnicodeText)=="synthetic test only","Protected clipboard lacks text");
            foreach(string format in new[]{"ExcludeClipboardContentFromMonitorProcessing","CanIncludeInClipboardHistory","CanUploadToCloudClipboard"})Assert(clipboard.GetDataPresent(format),"Copied credentials can enter Windows history/cloud clipboard");
            var generated=new HashSet<string>();for(int i=0;i<80;i++){string value=VaultStore.Generate(24);Assert(value.Length==24 && generated.Add(value),"Generator repeated a password or changed length");}
            Reject(()=>VaultStore.Generate(2),"Generator accepted unsafe length");
            // Layout/locking checks use a fresh private dummy vault path.
            string uiPath=System.IO.Path.Combine(directory,"ui.kdbx");
            using(var control=new VaultControl(uiPath)) {
                control.Size=new Size(900,700);control.CreateControl();
                string preview=Environment.GetEnvironmentVariable("MESSENGER_VAULT_TEST_PREVIEW");
                if(!String.IsNullOrEmpty(preview))using(var bitmap=new Bitmap(control.Width,control.Height)){control.DrawToBitmap(bitmap,control.ClientRectangle);bitmap.Save(System.IO.Path.Combine(preview,"vault-gate.png"));}
                var store=(VaultStore)Field(control,"store");
                ((TextBox)Field(control,"master")).Text=master;((TextBox)Field(control,"confirmation")).Text=master;Call(control,"UnlockOrCreate");
                Assert(store.IsOpen,"Create button did not open the vault");
                var title=(TextBox)Field(control,"title");var pass=(TextBox)Field(control,"password");title.Text="Synthetic account";pass.Text=secret;((TextBox)Field(control,"username")).Text=user;((TextBox)Field(control,"url")).Text="https://example.invalid";((TextBox)Field(control,"notes")).Text="Synthetic account details. No real credentials are used in these checks.";
                Assert((bool)Field(control,"dirty"),"Editing did not enable saving");Call(control,"SaveEntry");Assert(store.Entries.Count()==1,"Save button did not persist login");
                var tags=(TextBox)Field(control,"tags");tags.Text="Gaming, Personal";Call(control,"ToggleFavorite");
                Assert(!VaultStore.IsFavorite(store.Entries.First()),"Favorite edited the vault before Save");
                Call(control,"SaveEntry");Assert(VaultStore.IsFavorite(store.Entries.First()),"Favorite action did not persist on Save");
                var grid=(DataGridView)Field(control,"list");Call(control,"SetFilter","favorites");Assert(grid.Rows.Count==1,"Favorites view lost its item");
                ((TextBox)Field(control,"search")).Text="Gaming";Assert(grid.Rows.Count==1,"Tag search did not find the tagged item");
                ((TextBox)Field(control,"search")).Clear();
                Call(control,"SetTag","Personal");Assert(grid.Rows.Count==1,"Tag filter lost a matching favorite");
                Call(control,"SetTag","Absent tag");Assert(grid.Rows.Count==0,"Tag filter included non-matching items");
                Call(control,"SetTag","");tags.Text+=", Work";Call(control,"SetFilter","all");
                Assert((bool)Field(control,"dirty") && tags.Text.Contains("Work"),"Changing views discarded unsaved organization edits");Call(control,"SaveEntry");
                Call(control,"SetFilter","health");Assert(grid.Rows.Count==0,"Health view included a login without local issues");
                Assert(((Label)Field(control,"emptyList")).Text.Contains("No local issues"),"Empty health view is misleading");
                Call(control,"SetFilter","all");
                foreach(int width in new[]{640,900,1280}) {
                    control.Size=new Size(width,760);control.PerformLayout();
                    var editor=(Panel)Field(control,"editor");editor.PerformLayout();
                    foreach(string field in new[]{"title","username","password","url","notes","tags"}) {
                        var input=(TextBox)Field(control,field);
                        Assert(input.Width>100,"Narrow vault layout collapsed "+field);
                        Assert(input.Parent.Width>=input.Right,"Field escapes its rounded container: "+field);
                        Assert(input.Bottom<=input.Parent.Height,"Field text is clipped vertically: "+field);
                        Assert(input.BorderStyle==BorderStyle.None,"Vault field lost its modern container");
                    }
                    var saveButton=(Button)Field(control,"save");
                    Assert(saveButton.Parent.Parent.Parent==editor.Parent,"Save actions scroll out of the editor");
                    Assert(saveButton.Right<=saveButton.Parent.ClientSize.Width,"Save action clipped at narrow width");
                    var eye=(CheckBox)Field(control,"reveal");
                    Assert(eye.Parent==pass.Parent,"Reveal is not integrated with its password field");
                    Assert(pass.Right<=eye.Left,"Password text overlaps its reveal action");
                    foreach(var button in saveButton.Parent.Controls.Cast<Control>())
                        Assert(button.Left>=0 && button.Right<=button.Parent.ClientSize.Width,"Footer action escapes the available width");
                    if(!String.IsNullOrEmpty(preview))using(var bitmap=new Bitmap(control.Width,control.Height)){control.DrawToBitmap(bitmap,control.ClientRectangle);bitmap.Save(System.IO.Path.Combine(preview,"vault-"+width+".png"));}
                }
                control.Size=new Size(900,700);
                if(!String.IsNullOrEmpty(preview)){
                    ((TextBox)Field(control,"notes")).AppendText(" Previewing unsaved changes.");
                    using(var bitmap=new Bitmap(control.Width,control.Height)){control.DrawToBitmap(bitmap,control.ClientRectangle);bitmap.Save(System.IO.Path.Combine(preview,"vault-editing.png"));}
                    Call(control,"LoadEntry",store.Entries.First());
                }
                var search=(TextBox)Field(control,"search");search.Text="Synthetic";Assert(!(bool)Field(control,"dirty"),"Searching dirtied a saved login");
                ((CheckBox)Field(control,"reveal")).Checked=true;Assert(!pass.UseSystemPasswordChar,"Show password does not reveal it");
                var history=(Form)typeof(VaultControl).GetMethod("CreateHistoryDialog",BindingFlags.Instance|BindingFlags.NonPublic).Invoke(control,null);
                Func<Control,IEnumerable<Control>> descendants=null;descendants=root=>root.Controls.Cast<Control>().SelectMany(c=>new[]{c}.Concat(descendants(c)));
                Action<Control> materializeHistory=null;materializeHistory=root=>{var handle=root.Handle;foreach(Control child in root.Controls)materializeHistory(child);root.PerformLayout();};materializeHistory(history);
                var historySearch=descendants(history).OfType<TextBox>().Single(t=>t.AccessibleName=="Search login history");
                var historyPassword=descendants(history).OfType<TextBox>().Single(t=>t.AccessibleName=="Historical password");
                var historyList=descendants(history).OfType<ListBox>().Single();
                Assert(historyList.Items.Count>0 && historyPassword.UseSystemPasswordChar,"Encrypted history is missing or reveals passwords by default");
                historySearch.Text="no-such-synthetic-version-397";Assert(historyList.Items.Count==0 && historyPassword.Text=="","History search leaves unrelated historical passwords visible");historySearch.Clear();
                if(!String.IsNullOrEmpty(preview))using(var bitmap=new Bitmap(history.Width,history.Height)){history.DrawToBitmap(bitmap,history.ClientRectangle);bitmap.Save(System.IO.Path.Combine(preview,"vault-history.png"));}
                Call(control,"LockVault");Assert(!store.IsOpen && title.Text=="" && pass.Text=="" && tags.Text=="" && ((Label)Field(control,"healthDetail")).Text=="","Lock left sensitive fields populated");
                Assert(history.IsDisposed && historyPassword.Text=="","Lock left history or a historical password open");
                Assert(pass.UseSystemPasswordChar,"Password is visible by default");
                Assert(((Label)Field(control,"detailTitle")).Text=="New login" && ((VaultAvatar)Field(control,"entryAvatar")).Text=="","Lock left the account identity in detail chrome");
                Assert(!((TextBox)Field(control,"confirmation")).Parent.Visible,"Unlock screen shows an unused confirmation field");
                var unlockCard=((Panel)Field(control,"gate")).Controls[0];
                Assert(unlockCard.Width>300 && unlockCard.Width<=control.Width,"Unlock card collapsed or overflowed");
                ((TextBox)Field(control,"master")).Text="wrong password";Call(control,"UnlockOrCreate");Assert(!store.IsOpen,"Unlock button accepted wrong password");
                ((TextBox)Field(control,"master")).Text=master;Call(control,"UnlockOrCreate");Assert(store.IsOpen && store.Entries.Count()==1 && VaultStore.IsFavorite(store.Entries.First()) && VaultStore.Tags(store.Entries.First()).Contains("Gaming"),"Unlock lost login organization metadata");
                var privateBox=(TextBox)Field(control,"privateKey");var publicBox=(TextBox)Field(control,"publicKey");var passphraseBox=(TextBox)Field(control,"passphrase");
                Call(control,"SetFilter","ssh");Assert(grid.Rows.Count==0 && ((Label)Field(control,"emptyList")).Text.Contains("No SSH keys"),"SSH view lists logins");
                Call(control,"NewEntry");Assert((bool)Field(control,"editingSsh") && ((Label)Field(control,"detailTitle")).Text=="New SSH key","+ in the SSH view doesn't start an SSH key");
                title.Text="Synthetic SSH key";privateBox.Text=plainPrivate;passphraseBox.Text="";
                Assert(SshKey.ParsePublic(publicBox.Text).Blob.SequenceEqual(plainInfo.PublicBlob),"Pasting a private key didn't fill in its public key");
                Assert(!(bool)Field(control,"privateShown") && passphraseBox.UseSystemPasswordChar,"Private key or passphrase visible by default");
                Call(control,"SaveEntry");Assert(store.Entries.Count(SshKey.IsSshKey)==1 && grid.Rows.Count==1,"Save didn't store the SSH key");
                foreach(int width in new[]{640,1280}) {
                    control.Size=new Size(width,760);control.PerformLayout();((Panel)Field(control,"editor")).PerformLayout();
                    foreach(var input in new[]{publicBox,privateBox,passphraseBox})Assert(input.Width>100 && input.Parent.Width>=input.Right,"SSH field escapes its container: "+input.AccessibleName);
                }
                control.Size=new Size(900,760);
                if(!String.IsNullOrEmpty(preview))using(var bitmap=new Bitmap(control.Width,control.Height)){control.DrawToBitmap(bitmap,control.ClientRectangle);bitmap.Save(System.IO.Path.Combine(preview,"vault-ssh.png"));}
                Call(control,"SetFilter","all");Assert(grid.Rows.Count==1 && !(bool)Field(control,"editingSsh"),"Logins view lists SSH keys");
                Assert(!((Dictionary<PwEntry,VaultIssue>)Field(control,"health")).Keys.Any(SshKey.IsSshKey),"Password health reviews SSH keys");
                Call(control,"SetFilter","ssh");Assert(privateBox.Text==SshKey.NormalizePrivate(plainPrivate),"Selecting the SSH key didn't load it");
                string dropped=System.IO.Path.Combine(directory,"id_dropped");File.WriteAllText(dropped,otherPrivate);File.WriteAllText(dropped+".pub",otherPublic);
                string junk=System.IO.Path.Combine(directory,"notes.txt");File.WriteAllText(junk,"not a key");
                var dropData=new DataObject(DataFormats.FileDrop,new[]{dropped+".pub"});
                Assert(((string[])typeof(VaultControl).GetMethod("DroppedFiles",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{dropData})).Length==1,"Dropped key file wasn't recognized");
                Call(control,"ShowDrop",new DragEventArgs(dropData,0,0,0,DragDropEffects.Copy,DragDropEffects.None));
                Assert((bool)Field(control,"dropAllowed") && ((string)Field(control,"dropText")).Contains("id_dropped"),"Unlocked vault doesn't offer to take the dropped key");
                Call(control,"HideDrop");
                Call(control,"DropSshFiles",(object)new[]{junk});
                Assert(Field(control,"editing")!=null && privateBox.Text==SshKey.NormalizePrivate(plainPrivate),"Dropping a non-key file changed the open entry");
                Call(control,"DropSshFiles",(object)new[]{dropped+".pub"});
                Assert(store.Entries.Count(SshKey.IsSshKey)==2 && !(bool)Field(control,"dirty"),"Dropping a key didn't save it straight away");
                Assert(Field(control,"editing")!=null && (bool)Field(control,"editingSsh") && title.Text=="id_dropped","Dropped key isn't the one shown");
                Assert(privateBox.Text==SshKey.NormalizePrivate(otherPrivate) && SshKey.ParsePublic(publicBox.Text).Line==SshKey.ParsePublic(otherPublic).Line,"Dropping the .pub didn't bring its private key along");
                Call(control,"DropSshFiles",(object)new[]{dropped});
                Assert(store.Entries.Count(SshKey.IsSshKey)==2,"Dropping the same key twice saved a duplicate");
                string dotSsh=System.IO.Path.Combine(directory,"dot-ssh");Directory.CreateDirectory(dotSsh);
                File.WriteAllText(System.IO.Path.Combine(dotSsh,"id_rsa"),rsaPrivate);File.WriteAllText(System.IO.Path.Combine(dotSsh,"id_rsa.pub"),rsaPublic);
                File.WriteAllText(System.IO.Path.Combine(dotSsh,"id_dropped"),otherPrivate);File.WriteAllText(System.IO.Path.Combine(dotSsh,"config"),"Host example\n  User git\n");File.WriteAllText(System.IO.Path.Combine(dotSsh,"known_hosts"),"example.invalid ssh-ed25519 AAAA\n");
                Call(control,"DropSshFiles",(object)new[]{dotSsh});
                var stored=store.Entries.Where(SshKey.IsSshKey).Select(e=>e.Strings.ReadSafe(PwDefs.TitleField)).OrderBy(t=>t).ToList();
                Assert(stored.Count==3 && stored.Contains("id_rsa") && title.Text=="id_rsa","Dropping a whole .ssh folder didn't add just the new key: "+String.Join(",",stored));
                string ppk=System.IO.Path.Combine(directory,"putty.ppk");File.WriteAllText(ppk,"PuTTY-User-Key-File-3: ssh-ed25519\nEncryption: none\nComment: synthetic\n");File.WriteAllText(System.IO.Path.Combine(directory,"putty.pub"),lockedPublic);
                Call(control,"DropSshFiles",(object)new[]{ppk});
                Assert(title.Text=="putty.ppk" && SshKey.ParsePublic(publicBox.Text).Blob.SequenceEqual(SshKey.ParsePublic(lockedPublic).Blob),"A PuTTY key didn't pair with its .pub");
                Call(control,"LockVault");Assert(privateBox.Text=="" && publicBox.Text=="" && passphraseBox.Text=="","Lock left SSH key material in the editor");
                Call(control,"ShowDrop",new DragEventArgs(dropData,0,0,0,DragDropEffects.Copy,DragDropEffects.None));
                Assert(!(bool)Field(control,"dropAllowed"),"Locked vault accepts dropped keys");Call(control,"HideDrop");
                Func<Control,bool> Shown=c=>(bool)typeof(Control).GetMethod("GetState",System.Reflection.BindingFlags.NonPublic|System.Reflection.BindingFlags.Instance).Invoke(c,new object[]{2});
                var resetButton=(Control)Field(control,"gateReset");var cancelButton=(Control)Field(control,"gateCancel");var confirmBox=(TextBox)Field(control,"confirmation");var masterBox=(TextBox)Field(control,"master");
                Assert(Shown(resetButton) && !Shown(cancelButton),"Unlock screen lacks the forgot-password action");
                ((Button)resetButton).PerformClick();
                Assert(Shown(confirmBox.Parent) && Shown(cancelButton) && !Shown(resetButton) && ((Label)Field(control,"gateTitle")).Text=="Start a new vault","Reset screen isn't shown inside the vault");
                ((Button)cancelButton).PerformClick();
                Assert(File.Exists(uiPath) && Shown(resetButton) && !Shown(confirmBox.Parent),"Cancelling reset changed the vault or the unlock screen");
                ((Button)resetButton).PerformClick();masterBox.Text=changedMaster;confirmBox.Text=changedMaster+"x";Call(control,"UnlockOrCreate");
                Assert(!store.IsOpen && store.Entries.Count()==0 && File.Exists(uiPath) && Directory.GetFiles(directory,"ui*.reset-*").Length==0,"Mismatched reset passwords still reset the vault");
                masterBox.Text=changedMaster;confirmBox.Text=changedMaster;Call(control,"UnlockOrCreate");
                Assert(store.IsOpen && !store.Entries.Any() && Directory.GetFiles(directory,"*.reset-*").Length>0,"Reset didn't start a new empty vault");
                Call(control,"LockVault");Assert(Shown(resetButton) && !Shown(confirmBox.Parent),"Locking after reset didn't return to unlock");
                masterBox.Text=changedMaster;Call(control,"UnlockOrCreate");Assert(store.IsOpen,"New master password doesn't open the reset vault");
            }
            using(var dock=new DockForm(new Preferences {PasswordsEnabled=true,MailEnabled=false,T3Enabled=false,DonutEnabled=false,NotesEnabled=false,BlueDialEnabled=false,WebTabsEnabled=false,DiscordProfiles=new List<DiscordProfile>{new DiscordProfile {Name="Test",Executable="Missing.exe"}}},System.IO.Path.Combine(directory,"dock.kdbx"))) {
                var header=(Form)Field(dock,"header");
                try {
                    var tabs=(List<TabButton>)Field(dock,"tabs");var profiles=(List<DiscordProfile>)Field(dock,"profiles");int index=profiles.FindIndex(p=>p!=null && p.PasswordManager);
                    Assert(index==2 && tabs[index].Text=="Passwords","Password manager tab missing");
                    var vault=(VaultControl)Field(dock,"vault");Call(dock,"SelectClient",index);
                    var dockStore=(VaultStore)Field(vault,"store");dockStore.Create(master);
                    ((TextBox)Field(vault,"password")).Text=secret;
                    Call(dock,"SelectClient",0);
                    Assert(!dockStore.IsOpen && ((TextBox)Field(vault,"password")).Text=="","Switching away from Passwords did not lock and clear it");
                    Call(dock,"SelectClient",index);
                    Assert(!(bool)typeof(DockForm).GetMethod("IsDiscordClient",BindingFlags.Instance|BindingFlags.NonPublic).Invoke(dock,new object[]{index}),"Vault treated as native Discord client");
                    Assert(!((ToolStripMenuItem)Field(dock,"connectItem")).Available,"Internal vault offers native-client Connect");
                    Assert(!((ToolStripMenuItem)Field(dock,"renameItem")).Available,"Vault offers Discord rename");
                    Assert((int)Field(dock,"activeDiscord")==0,"Selecting Passwords replaced active Discord identity");
                    Call(dock,"BeginConnect",index,false);Assert(((List<SavedClient>)Field(dock,"clients"))[index]==null,"Vault tried to attach a native process");
                    Call(dock,"CloseClient",index,false);Assert(profiles[index].Closed,"Vault tab cannot be closed");
                    Call(dock,"BuildAddMenu");Assert(((ContextMenuStrip)Field(dock,"addMenu")).Items.Cast<ToolStripItem>().Any(i=>i.Text=="Reopen Passwords"),"Vault tab cannot be reopened");
                } finally {header.Dispose();}
            }
            Console.WriteLine("PASS: official KDBX engine and Argon2id settings; no plaintext fields on disk; wrong-password and tamper rejection; encrypted save/reopen, editing history, backups, delete and master-password changes; disk-change protection; secure generation; encrypted favorites and tags persistence, normalization and validation; local weak/reused/missing checks; favorites and tag search filters; clearing UI on lock; modern field bounds and fixed save actions at 640/900/1280px; unlock layout; internal password tab identity, close/reopen, menus and native-client isolation; SSH key pairs stored as protected attachments with matching fingerprints, rebuilt public keys, pair-mismatch rejection, owner-only exported private keys, a separate SSH view kept out of password health, and cleared on lock.");
        } finally {
            // Every artifact is synthetic, under this exact test-owned directory.
            string resolved=System.IO.Path.GetFullPath(directory),tempRoot=System.IO.Path.GetFullPath(System.IO.Path.GetTempPath()).TrimEnd(System.IO.Path.DirectorySeparatorChar)+System.IO.Path.DirectorySeparatorChar;
            if(!resolved.StartsWith(tempRoot,StringComparison.OrdinalIgnoreCase) || !System.IO.Path.GetFileName(resolved).StartsWith("MessengerDock-vault-check-",StringComparison.Ordinal))throw new Exception("Unsafe test cleanup path");
            if(Directory.Exists(resolved))Directory.Delete(resolved,true);
        }
    }
}
