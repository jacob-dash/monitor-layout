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
            }
            using(var dock=new DockForm(new Preferences {PasswordsEnabled=true,MailEnabled=false,NotesEnabled=false,DiscordProfiles=new List<DiscordProfile>{new DiscordProfile {Name="Test",Executable="Missing.exe"}}},System.IO.Path.Combine(directory,"dock.kdbx"))) {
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
            Console.WriteLine("PASS: official KDBX engine and Argon2id settings; no plaintext fields on disk; wrong-password and tamper rejection; encrypted save/reopen, editing history, backups, delete and master-password changes; disk-change protection; secure generation; encrypted favorites and tags persistence, normalization and validation; local weak/reused/missing checks; favorites and tag search filters; clearing UI on lock; modern field bounds and fixed save actions at 640/900/1280px; unlock layout; internal password tab identity, close/reopen, menus and native-client isolation.");
        } finally {
            // Every artifact is synthetic, under this exact test-owned directory.
            string resolved=System.IO.Path.GetFullPath(directory),tempRoot=System.IO.Path.GetFullPath(System.IO.Path.GetTempPath()).TrimEnd(System.IO.Path.DirectorySeparatorChar)+System.IO.Path.DirectorySeparatorChar;
            if(!resolved.StartsWith(tempRoot,StringComparison.OrdinalIgnoreCase) || !System.IO.Path.GetFileName(resolved).StartsWith("MessengerDock-vault-check-",StringComparison.Ordinal))throw new Exception("Unsafe test cleanup path");
            if(Directory.Exists(resolved))Directory.Delete(resolved,true);
        }
    }
}
