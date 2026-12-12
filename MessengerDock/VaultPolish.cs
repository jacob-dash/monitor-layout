using System;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using KeePassLib;
using KeePassLib.Cryptography;

namespace MessengerDock {
    public sealed class VaultOptions {
        public int AutoLockMinutes=60,BackupReminderDays=30;
        public long LastBackupUtcTicks;
    }
    public sealed class VaultStrength : Control {
        int level;
        string caption="";
        public VaultStrength(){SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer,true);AccessibleName="Password strength";}
        public void UpdatePassword(string value) {
            if(String.IsNullOrEmpty(value)){Clear();return;}
            char[] chars=value.ToCharArray();uint bits;
            try{bits=QualityEstimation.EstimatePasswordBits(chars);}finally{Array.Clear(chars,0,chars.Length);}
            level=bits<40?1:bits<60?2:bits<80?3:4;
            caption="Password strength: "+new[]{"","Weak","Fair","Strong","Very strong"}[level];AccessibleDescription=caption;Invalidate();
        }
        public void Clear(){level=0;caption="";AccessibleDescription="";Invalidate();}
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.Clear(BackColor);if(level==0)return;float scale=DeviceDpi*VaultScale.Zoom/96f;
            Color ink=Chrome.Color(level==1?"#e06c6c":level==2?"#d9a657":"#7fbf8f");
            e.Graphics.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            float width=22*scale,gap=4*scale,bar=4*scale,top=(Height-bar)/2f;
            for(int i=0;i<4;i++)using(var shape=Chrome.Round(new RectangleF(2*scale+i*(width+gap),top,width,bar),bar/2))using(var brush=new SolidBrush(i<level?ink:Chrome.Color("#34322e")))e.Graphics.FillPath(brush,shape);
            int x=(int)(2*scale+4*(width+gap)+6*scale);
            TextRenderer.DrawText(e.Graphics,caption.Replace("Password strength: ",""),Font,new Rectangle(x,0,Math.Max(1,Width-x),Height),ink,TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding|TextFormatFlags.SingleLine);
        }
    }
    public sealed partial class VaultControl {
        VaultOptions vaultOptions;
        Action vaultSettingsChanged;
        readonly VaultStrength strength=new VaultStrength();
        Label localStatus,gateFoot;
        VaultButton historyButton,generatePassword;
        Form historyDialog;
        public static int EffectiveAutoLockMinutes(VaultOptions options){return new[]{1,5,10,15,30,60}.Contains(options.AutoLockMinutes)?options.AutoLockMinutes:60;}
        // Auto-lock follows Windows' own idle time: no keyboard or mouse input anywhere on the PC.
        [StructLayout(LayoutKind.Sequential)] struct LastInputInfo {public uint Size;public uint Time;}
        [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LastInputInfo info);
        public static TimeSpan SystemIdle(){var info=new LastInputInfo {Size=8};if(!GetLastInputInfo(ref info))return TimeSpan.Zero;return TimeSpan.FromMilliseconds(unchecked((uint)Environment.TickCount-info.Time));}
        public static bool AfkFor(int minutes){return SystemIdle()>=TimeSpan.FromMinutes(minutes);}
        public static string AutoLockText(int minutes){return minutes==60?"1 hour":minutes+" minute"+(minutes==1?"":"s");}
        public static bool IsBackupDue(VaultOptions options,DateTime utcNow) {
            if(options.BackupReminderDays<=0)return false;
            if(options.LastBackupUtcTicks<=0||options.LastBackupUtcTicks>DateTime.MaxValue.Ticks)return true;
            return utcNow-new DateTime(options.LastBackupUtcTicks,DateTimeKind.Utc)>=TimeSpan.FromDays(options.BackupReminderDays);
        }
        void ConfigureVaultMenu() {
            var autoLock=new ToolStripMenuItem("Auto-lock when away (no keyboard or mouse)");
            foreach(int value in new[]{1,5,10,15,30,60}) {
                int minutes=value;var item=new ToolStripMenuItem(AutoLockText(minutes)) {Checked=EffectiveAutoLockMinutes(vaultOptions)==minutes};
                item.Click+=(s,e)=>{vaultOptions.AutoLockMinutes=minutes;foreach(ToolStripMenuItem other in autoLock.DropDownItems)other.Checked=other==item;SaveVaultOptions();};autoLock.DropDownItems.Add(item);
            }
            var reminders=new ToolStripMenuItem("Encrypted backup reminders");
            foreach(int value in new[]{7,30,90,0}) {
                int days=value;var item=new ToolStripMenuItem(days==0?"Off":"Every "+days+" days") {Checked=vaultOptions.BackupReminderDays==days};
                item.Click+=(s,e)=>{vaultOptions.BackupReminderDays=days;foreach(ToolStripMenuItem other in reminders.DropDownItems)other.Checked=other==item;SaveVaultOptions();};reminders.DropDownItems.Add(item);
            }
            vaultMenu.Items.Add(new ToolStripSeparator());vaultMenu.Items.Add(autoLock);vaultMenu.Items.Add(reminders);
        }
        void SaveVaultOptions(){RefreshVaultStatus();if(vaultSettingsChanged!=null)vaultSettingsChanged();}
        void RefreshVaultStatus() {
            if(gateFoot!=null)gateFoot.Text="Encrypted on this device\nAuto-locks after "+AutoLockText(EffectiveAutoLockMinutes(vaultOptions))+" away from keyboard and mouse.";
            if(localStatus==null)return;
            bool due=store.IsOpen&&store.Entries.Any()&&IsBackupDue(vaultOptions,DateTime.UtcNow);
            localStatus.Text=due?"Backup recommended":"Encrypted on this device";localStatus.ForeColor=due?Chrome.Color("#d9a657"):muted;
            tips.SetToolTip(localStatus,due?"Export an encrypted backup from Vault options. Your automatic local backup stays on this computer.":"Your vault is encrypted locally. Export a backup to keep a separate copy.");
        }
        void UpdateStrength(){if(store.IsOpen)strength.UpdatePassword(password.Text);else strength.Clear();}
        void ShowHistory() {
            if(!store.IsOpen||editing==null)return;
            Touch();using(var d=CreateHistoryDialog())d.ShowDialog(FindForm());historyDialog=null;
        }
        Form CreateHistoryDialog() {
            var d=new PolishDialog("Login history",660,485);
                historyDialog=d;var versions=editing.History.ToArray().OrderByDescending(v=>v.LastModificationTime).ToArray();
                var searchHistory=new TextBox {Dock=DockStyle.Fill,BorderStyle=BorderStyle.None,BackColor=card,ForeColor=text,AccessibleName="Search login history"};
                var searchFrame=new VaultCard {Dock=DockStyle.Top,Height=44,Padding=new Padding(12),Fill=card,Stroke=card};searchFrame.Controls.Add(searchHistory);searchHistory.HandleCreated+=(s,e)=>SetCue(searchHistory.Handle,0x1501,new IntPtr(1),"Search history by name, username or date");
                var listHistory=new ListBox {Dock=DockStyle.Fill,BackColor=sidebar,ForeColor=text,BorderStyle=BorderStyle.None,DrawMode=DrawMode.OwnerDrawFixed,ItemHeight=34,IntegralHeight=false};
                listHistory.DrawItem+=(s,e)=>{PolishDialog.PaintListRow(e,sidebar);if(e.Index>=0)TextRenderer.DrawText(e.Graphics,listHistory.Items[e.Index].ToString(),d.Font,new Rectangle(e.Bounds.Left+10,e.Bounds.Top+7,e.Bounds.Width-20,e.Bounds.Height-7),text,TextFormatFlags.EndEllipsis);};
                var details=new Panel {Dock=DockStyle.Bottom,Height=130,Padding=new Padding(0,12,0,0)};
                var account=new Label {Dock=DockStyle.Top,Height=26,ForeColor=muted,AutoEllipsis=true};
                var historicalPassword=new TextBox {Dock=DockStyle.Top,ReadOnly=true,UseSystemPasswordChar=true,BackColor=card,ForeColor=text,BorderStyle=BorderStyle.None,AccessibleName="Historical password"};
                var historicalFrame=new VaultCard {Dock=DockStyle.Top,Height=42,Padding=new Padding(12,10,12,6),Fill=card,Stroke=card};historicalFrame.Controls.Add(historicalPassword);
                var actions=new FlowLayoutPanel {Dock=DockStyle.Bottom,Height=42};
                var show=new VaultReveal {Size=new Size(36,36),BackColor=surface,ForeColor=muted};show.CheckedChanged+=(s,e)=>historicalPassword.UseSystemPasswordChar=!show.Checked;
                actions.Controls.Add(show);actions.Controls.Add(PolishDialog.ActionButton("Copy password",()=>{if(store.IsOpen&&historicalPassword.Text.Length>0)Copy(historicalPassword.Text);},false,160));
                actions.Controls.Add(new Label {Text="Read-only encrypted history",AutoSize=true,ForeColor=muted,Margin=new Padding(8,10,0,0)});
                details.Controls.Add(historicalFrame);details.Controls.Add(account);details.Controls.Add(actions);
                bool historyClosing=false;
                Action refresh=()=>{if(historyClosing)return;listHistory.Items.Clear();historicalPassword.Clear();account.Text="";show.Checked=false;foreach(var version in versions) {
                    string name=version.Strings.ReadSafe(PwDefs.TitleField),user=version.Strings.ReadSafe(PwDefs.UserNameField),date=version.LastModificationTime.ToLocalTime().ToString("g");
                    if((name+"\n"+user+"\n"+date).IndexOf(searchHistory.Text,StringComparison.CurrentCultureIgnoreCase)>=0)listHistory.Items.Add(new HistoryRow {Entry=version,Label=date+"  -  "+name});
                }if(listHistory.Items.Count>0)listHistory.SelectedIndex=0;else account.Text=versions.Length==0?"No previous versions. History appears after editing and saving a login.":"No matching versions.";};
                listHistory.SelectedIndexChanged+=(s,e)=>{show.Checked=false;historicalPassword.Clear();var row=listHistory.SelectedItem as HistoryRow;if(row==null||!store.IsOpen)return;account.Text=row.Entry.Strings.ReadSafe(PwDefs.UserNameField);historicalPassword.Text=row.Entry.Strings.ReadSafe(PwDefs.PasswordField);Touch();};
                searchHistory.TextChanged+=(s,e)=>{Touch();refresh();};
                d.Body.Controls.Add(listHistory);d.Body.Controls.Add(searchFrame);d.Body.Controls.Add(details);listHistory.BringToFront();
                Action clear=()=>{if(historyClosing)return;historyClosing=true;searchHistory.Clear();listHistory.Items.Clear();historicalPassword.Clear();account.Text="";Array.Clear(versions,0,versions.Length);historyDialog=null;};
                d.FormClosed+=(s,e)=>clear();d.ClearOnDispose=clear;refresh();return d;
        }
        sealed class HistoryRow {public PwEntry Entry;public string Label;public override string ToString(){return Label;}}
    }
}
