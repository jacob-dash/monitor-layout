using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;
using System.Xml.Serialization;
using MessengerDock;

// Synthetic controls and in-memory preferences only. Never launches clients,
// changes Windows startup registration, or reads a personal vault/profile.
static class PolishChecks {
    static void Assert(bool value,string error){if(!value)throw new Exception(error);}
    static object Field(object value,string name){return typeof(DockForm).GetField(name,BindingFlags.Instance|BindingFlags.NonPublic).GetValue(value);}
    static object Call(object value,string name,params object[] args){return typeof(DockForm).GetMethod(name,BindingFlags.Instance|BindingFlags.NonPublic).Invoke(value,args);}
    static IEnumerable<Control> Descendants(Control value){foreach(Control c in value.Controls){yield return c;foreach(var nested in Descendants(c))yield return nested;}}
    static void Materialize(Control c){var handle=c.Handle;foreach(Control child in c.Controls)Materialize(child);c.PerformLayout();}
    [STAThread]static void Main() {
        Application.EnableVisualStyles();
        var a=new DiscordProfile {Name="Personal test",Executable="Missing.exe",Folder="C:\\Missing",InstanceId=Guid.NewGuid().ToString("N"),Pinned=true,Accent="#6ac8b2",LaunchAtStartup=false};
        var b=new DiscordProfile {Name="Team test",Executable="Missing.exe",Folder="C:\\Missing",InstanceId=Guid.NewGuid().ToString("N"),Closed=true,StartupConfigured=true};
        var removed=new DiscordProfile {Name="Removed test",Executable="Missing.exe",Folder="C:\\Missing",InstanceId=Guid.NewGuid().ToString("N"),Removed=true};
        var settings=new Preferences {PasswordsEnabled=false,MailEnabled=false,T3Enabled=false,DonutEnabled=false,NotesEnabled=false,BlueDialEnabled=false,WebTabsEnabled=false,CloseToTray=true,StartWithWindows=true,MinimizeToTray=true,Vault=new VaultOptions {AutoLockMinutes=10,BackupReminderDays=7,LastBackupUtcTicks=DateTime.UtcNow.Ticks},DiscordProfiles=new List<DiscordProfile>{new DiscordProfile {Name="Legacy",Closed=true},a,b,removed}};
        using(var buffer=new MemoryStream()) {
            var serializer=new XmlSerializer(typeof(Preferences));serializer.Serialize(buffer,settings);buffer.Position=0;var saved=(Preferences)serializer.Deserialize(buffer);
            Assert(saved.CloseToTray&&saved.MinimizeToTray&&saved.StartWithWindows,"Tray/startup choices did not persist");
            Assert(saved.DiscordProfiles[1].Pinned&&!saved.DiscordProfiles[1].LaunchAtStartup&&saved.DiscordProfiles[1].Accent==a.Accent&&saved.DiscordProfiles[3].Removed,"Account appearance/startup/removal choices did not persist");
            Assert(saved.Vault.AutoLockMinutes==10&&saved.Vault.BackupReminderDays==7&&saved.Vault.LastBackupUtcTicks>0,"Vault preferences did not persist");
        }
        using(var dock=new DockForm(settings)) {
            Assert(!(bool)Field(dock,"persistenceEnabled"),"Synthetic host can overwrite personal preferences");
            Assert((bool)Call(dock,"IsClientClosed",2),"Manual-start account launches automatically");
            Assert(!(bool)Call(dock,"IsClientClosed",3),"Explicit startup choice fails to reopen a saved account");
            var order=(List<int>)Field(dock,"tabOrder");Assert(order[0]==2,"Pinned account was not ordered first");
            Call(dock,"BuildAddMenu");var plus=(ContextMenuStrip)Field(dock,"addMenu");
            Assert(plus.Items.Cast<ToolStripItem>().Any(i=>i.Text=="Manage accounts..."),"Account manager is inaccessible");
            Assert(!plus.Items.Cast<ToolStripItem>().Any(i=>i.Text.Contains("Removed")||i.Text.Contains("Legacy")),"Archived/legacy accounts clutter the menu");
            using(var dialog=(PolishDialog)Call(dock,"CreateAccountManager")) {
                Materialize(dialog);var list=Descendants(dialog).OfType<ListBox>().Single();var search=Descendants(dialog).OfType<TextBox>().Single();
                Assert(list.Items.Count==2,"Manager includes removed or legacy accounts");search.Text="Team";Assert(list.Items.Count==1,"Account manager search does not filter");search.Clear();
                foreach(var action in Descendants(dialog).OfType<VaultButton>())Assert(action.Left>=0&&action.Right<=action.Parent.ClientSize.Width&&action.Bottom<=action.Parent.ClientSize.Height,"Account action is clipped: "+action.Text);
                string previews=Environment.GetEnvironmentVariable("MESSENGER_VAULT_TEST_PREVIEW");if(!String.IsNullOrEmpty(previews))using(var bitmap=new Bitmap(dialog.Width,dialog.Height)){dialog.DrawToBitmap(bitmap,dialog.ClientRectangle);bitmap.Save(Path.Combine(previews,"accounts.png"));}
            }
            a.Pinned=false;Call(dock,"NormalizePinnedOrder");Call(dock,"MoveAccount",2,1,(Action<int>)(i=>{}));Assert(order.IndexOf(3)<order.IndexOf(2),"Account reorder moves through invisible legacy entries instead of the next saved account");
            var errors=(Dictionary<int,string>)Field(dock,"connectionErrors");errors[2]="Synthetic startup failure";
            typeof(DockForm).GetField("selected",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(dock,2);a.Closed=false;
            Call(dock,"UpdateChrome");Assert(((Label)Field(dock,"recoveryDetail")).Text.Contains("Synthetic startup failure"),"Failed connection has no actionable message");
            var deadlines=(List<DateTime>)Field(dock,"deadlines");deadlines[2]=DateTime.Now.AddSeconds(60);Call(dock,"UpdateChrome");Assert(((Label)Field(dock,"recoveryTitle")).Text.Contains("Starting"),"Startup has no distinct loading state");
            deadlines[2]=DateTime.Now.AddSeconds(-1);Call(dock,"CheckConnectionHealth");Assert(deadlines[2]==DateTime.MinValue&&errors.ContainsKey(2),"Expired startup remains indefinitely pending");
        }
        foreach(var work in new[]{new Rectangle(0,0,1920,1040),new Rectangle(-2160,0,2160,3768),new Rectangle(3840,-200,1919,1039)}) {
            var constrained=DockForm.ConstrainToWorkArea(new Rectangle(work.Right-50,work.Top-40,work.Width+100,work.Height+100),work);
            Assert(work.Contains(constrained)&&constrained.Size==work.Size,"Saved oversized bounds escape monitor work area");
        }
        string sessionA=RecoveryFiles.NewSessionName(),sessionB=RecoveryFiles.NewSessionName();
        Assert(sessionA!=sessionB&&RecoveryFiles.IsSessionName(sessionA)&&RecoveryFiles.IsSessionName(sessionB),"Dock restarts share a crash-recovery file");
        Assert(!RecoveryFiles.IsSessionName("../recovery.xml")&&!RecoveryFiles.IsSessionName("recovery.xml"),"Watchdog recovery accepts an unscoped or escaping session name");
        var options=new VaultOptions();Assert(VaultControl.EffectiveAutoLockMinutes(options)==60&&VaultControl.AutoLockText(60)=="1 hour","Default auto-lock changed");var idle=VaultControl.SystemIdle();Assert(idle>=TimeSpan.Zero&&idle<TimeSpan.FromDays(50)&&!VaultControl.AfkFor(100000),"Windows idle time unreadable");options.AutoLockMinutes=-1;Assert(VaultControl.EffectiveAutoLockMinutes(options)==60,"Invalid auto-lock disables protection");options.AutoLockMinutes=15;Assert(VaultControl.EffectiveAutoLockMinutes(options)==15,"Auto-lock preference is ignored");
        Assert(VaultControl.IsBackupDue(options,DateTime.UtcNow),"Missing exported backup has no reminder");options.LastBackupUtcTicks=DateTime.UtcNow.Ticks;Assert(!VaultControl.IsBackupDue(options,DateTime.UtcNow),"Just-exported backup is already overdue");options.LastBackupUtcTicks=DateTime.UtcNow.AddDays(-40).Ticks;Assert(VaultControl.IsBackupDue(options,DateTime.UtcNow),"Old backup is not flagged");options.BackupReminderDays=0;Assert(!VaultControl.IsBackupDue(options,DateTime.UtcNow),"Disabled backup reminder still appears");
        using(var strength=new VaultStrength()){strength.UpdatePassword("x");Assert(strength.AccessibleDescription.Contains("Weak"),"Weak password was not identified");strength.UpdatePassword("Cm8!vQ7#nJ4@pL9$xW2%tR6");Assert(strength.AccessibleDescription.Contains("strong"),"Strong password was not identified");strength.Clear();Assert(String.IsNullOrEmpty(strength.AccessibleDescription),"Strength metadata remains after locking");}
        Console.WriteLine("PASS: saved account manager search/layout, legacy/removal filtering, pinned order, startup and tray persistence; explicit loading/failure and expired-connection recovery; monitor-bound clamping; configurable auto-lock, backup reminders and strength clearing. No personal profiles, startup registry, or vault accessed.");
    }
}
