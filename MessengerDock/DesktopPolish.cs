using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace MessengerDock {
    public static class RecoveryFiles {
        public static string NewSessionName(){return "recovery-"+Guid.NewGuid().ToString("N")+".xml";}
        public static bool IsSessionName(string name){return name!=null&&System.Text.RegularExpressions.Regex.IsMatch(name,@"\Arecovery-[a-f0-9]{32}\.xml\z");}
        public static void Recover(string name) {
            if(name!="recovery.xml"&&!IsSessionName(name))throw new ArgumentException("Invalid recovery session.");
            string path=Storage.FilePath(name);if(!System.IO.File.Exists(path))return;
            var records=Storage.Read<List<SavedClient>>(name);
            // Never let an old watchdog undo a later dock's reattachment.
            // Each new dock records its own recovery session independently.
            foreach(var record in records)try{if(!record.IsHostedByRunningDock())record.Restore();}catch(Exception error){Storage.Log(error);}
            if(name!="recovery.xml")System.IO.File.Delete(path);
            else if(!records.Any(r=>r.IsHostedByRunningDock()))Storage.Save(name,new List<SavedClient>());
        }
    }
    public sealed class PolishDialog : Form {
        public readonly Panel Body=new Panel();
        public Action ClearOnDispose;
        public PolishDialog(string title,int width=680,int height=490) {
            Text=title;FormBorderStyle=FormBorderStyle.None;StartPosition=FormStartPosition.CenterParent;
            ShowInTaskbar=false;BackColor=Chrome.Color("#22211e");ForeColor=Chrome.Color("#ece8e1");
            Font=new Font("Segoe UI Variable Text",10);AutoScaleMode=AutoScaleMode.None;
            ClientSize=new Size(width,height);Padding=new Padding(20,54,20,20);DoubleBuffered=true;
            var heading=new Label {Text=title,AutoSize=true,Font=new Font("Segoe UI Variable Text Semibold",15),Location=new Point(20,16)};
            Controls.Add(heading);var close=new ChromeButton("Close dialog","close") {Size=new Size(32,32),Location=new Point(width-42,10),Anchor=AnchorStyles.Top|AnchorStyles.Right,BackColor=BackColor};
            close.Click+=(s,e)=>Close();Controls.Add(close);Body.Dock=DockStyle.Fill;Controls.Add(Body);
            KeyPreview=true;KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Escape){e.Handled=true;Close();}};
            heading.MouseDown+=(s,e)=>{if(e.Button==MouseButtons.Left){Native.ReleaseCapture();Native.SendMessage(Handle,0xA1,new IntPtr(2),IntPtr.Zero);}};
        }
        float layoutDpi=96;
        bool dpiInitialized;
        static IEnumerable<Control> AllControls(Control root){yield return root;foreach(Control child in root.Controls)foreach(var nested in AllControls(child))yield return nested;}
        void ScaleDialog(float dpi) {
            if(dpi<=0||Math.Abs(dpi-layoutDpi)<0.1f)return;
            var fonts=AllControls(this).Select(c=>new KeyValuePair<Control,Font>(c,c.Font)).ToArray();
            float ratio=dpi/layoutDpi;layoutDpi=dpi;Scale(new SizeF(ratio,ratio));
            foreach(var entry in fonts)entry.Key.Font=entry.Value;
        }
        protected override void OnHandleCreated(EventArgs e){base.OnHandleCreated(e);if(!dpiInitialized){dpiInitialized=true;ScaleDialog(Native.GetDpiForWindow(Handle));}}
        protected override void WndProc(ref Message m){if(m.Msg==0x02E0 && dpiInitialized){base.WndProc(ref m);ScaleDialog(m.WParam.ToInt64()&0xffff);return;}base.WndProc(ref m);}
        protected override void Dispose(bool disposing){if(disposing&&ClearOnDispose!=null){var clear=ClearOnDispose;ClearOnDispose=null;clear();}base.Dispose(disposing);}
        protected override void OnPaint(PaintEventArgs e){base.OnPaint(e);using(var p=new Pen(Chrome.Color("#3a3834")))e.Graphics.DrawRectangle(p,0,0,Width-1,Height-1);}
        public static void PaintListRow(DrawItemEventArgs e,Color background){using(var brush=new SolidBrush((e.State&DrawItemState.Selected)!=0?Chrome.Color("#33312d"):background))e.Graphics.FillRectangle(brush,e.Bounds);}
        public static VaultButton ActionButton(string label,Action action,bool primary=false,int width=125) {
            var b=new VaultButton {Text=label,Primary=primary,Secondary=!primary,ForeColor=Chrome.Color("#ece8e1"),BackColor=Chrome.Color("#22211e"),Font=new Font("Segoe UI Variable Text",9.5f),Size=new Size(width,36),Margin=new Padding(0,0,8,8)};
            b.Click+=(s,e)=>action();return b;
        }
        public static bool Confirm(IWin32Window owner,string title,string message,string action) {
            using(var d=new PolishDialog(title,460,230)) {
                d.Body.Controls.Add(new Label {Text=message,Dock=DockStyle.Fill,ForeColor=Chrome.Color("#b8b2a8")});
                var row=new FlowLayoutPanel {Dock=DockStyle.Bottom,Height=44,FlowDirection=FlowDirection.RightToLeft};
                row.Controls.Add(ActionButton(action,()=>{d.DialogResult=DialogResult.OK;d.Close();},true));row.Controls.Add(ActionButton("Cancel",()=>d.Close(),false,90));d.Body.Controls.Add(row);
                return d.ShowDialog(owner)==DialogResult.OK;
            }
        }
    }
    public partial class DockForm {
        readonly Dictionary<int,string> connectionErrors=new Dictionary<int,string>();
        readonly Dictionary<int,DateTime> connectedAt=new Dictionary<int,DateTime>();
        Panel recoveryPanel;
        Label recoveryTitle,recoveryDetail;
        VaultButton retryAction,restartAction;
        NotifyIcon tray;
        bool exitRequested;
        readonly ToolStripMenuItem restartItem=new ToolStripMenuItem("Restart this account");
        static readonly string[] AccountColors={"","#d97757","#6ac8b2","#d9a657","#e891b8","#69b9ef"};
        [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern int GetWindowText(IntPtr h,System.Text.StringBuilder value,int size);
        [DllImport("user32.dll",CharSet=CharSet.Unicode,EntryPoint="SendMessageW")]static extern IntPtr SetSearchCue(IntPtr h,int message,IntPtr value,string text);
        static string WindowCaption(IntPtr h){var b=new System.Text.StringBuilder(512);GetWindowText(h,b,b.Capacity);return b.ToString();}
        public static Rectangle ConstrainToWorkArea(Rectangle bounds,Rectangle work) {
            int width=Math.Min(bounds.Width,work.Width),height=Math.Min(bounds.Height,work.Height);
            return new Rectangle(Math.Max(work.Left,Math.Min(bounds.Left,work.Right-width)),Math.Max(work.Top,Math.Min(bounds.Top,work.Bottom-height)),width,height);
        }
        void BuildRecovery() {
            recoveryPanel=new Panel {Dock=DockStyle.Fill,BackColor=BackColor};
            var card=new Panel {Size=new Size(S(450),S(200)),BackColor=Color.Transparent};
            recoveryTitle=new Label {AutoSize=false,Font=new Font("Segoe UI Variable Text Semibold",17),ForeColor=ForeColor,Dock=DockStyle.Top,Height=S(40)};
            recoveryDetail=new Label {Dock=DockStyle.Top,Height=S(85),ForeColor=Chrome.Color("#b8b2a8"),Padding=new Padding(0,S(8),0,0)};
            var row=new FlowLayoutPanel {Dock=DockStyle.Bottom,Height=S(46)};
            retryAction=PolishDialog.ActionButton("Retry",()=>BeginConnect(selected,true),true);
            restartAction=PolishDialog.ActionButton("Restart account",()=>RestartAccount(selected),false,150);retryAction.Size=new Size(S(125),S(36));restartAction.Size=new Size(S(150),S(36));row.Controls.Add(retryAction);row.Controls.Add(restartAction);
            card.Controls.Add(recoveryDetail);card.Controls.Add(recoveryTitle);card.Controls.Add(row);recoveryPanel.Controls.Add(card);
            recoveryPanel.Resize+=(s,e)=>{card.Width=Math.Min(S(450),Math.Max(1,recoveryPanel.Width-S(48)));card.Location=new Point(Math.Max(S(16),(recoveryPanel.Width-card.Width)/2),Math.Max(S(16),(recoveryPanel.Height-card.Height)/2));};
            viewport.Controls.Add(recoveryPanel);
            menu.Items.Add(new ToolStripSeparator());menu.Items.Add("Manage accounts...",null,(s,e)=>ShowAccountManager());
            restartItem.Click+=(s,e)=>RestartAccount(selected);menu.Items.Add(restartItem);
            menu.Items.Add("App settings...",null,(s,e)=>ShowAppSettings());
            menu.Items.Add("Exit Messenger Dock",null,(s,e)=>{exitRequested=true;Close();});
            tray=new NotifyIcon {Icon=Icon,Text="Messenger Dock",Visible=preferences.HideTaskbarButton};
            var trayMenu=new ModernMenu();trayMenu.Items.Add("Open Messenger Dock",null,(s,e)=>RestoreFromTray());trayMenu.Items.Add("Exit",null,(s,e)=>{exitRequested=true;Close();});
            tray.ContextMenuStrip=trayMenu;tray.DoubleClick+=(s,e)=>RestoreFromTray();
            header.TileRequested=area=>{if(IsDisposed||closing)return;BeginInvoke((Action)(()=>{WindowState=FormWindowState.Normal;Bounds=ConstrainToWorkArea(area,Screen.FromRectangle(area).WorkingArea);Fit();QueueClientInputReset();SavePreferences();}));};
        }
        void UpdateRecovery(bool attached,bool pending,bool showVault) {
            if(recoveryPanel==null)return;
            recoveryPanel.BackColor=BackColor;
            bool showRecovery=!attached&&!showVault;recoveryPanel.Visible=showRecovery;
            if(showRecovery) {
                string error;bool failed=connectionErrors.TryGetValue(selected,out error);
                recoveryTitle.Text=IsClientClosed(selected)?"No client open":pending?"Starting "+ClientLabel(selected):failed?"Couldn't open "+ClientLabel(selected):"Ready when you are";
                if(IsBlueDialClient(selected) && !IsClientClosed(selected)) {
                    recoveryDetail.Text=failed?error:pending?"Waiting for the Phone window.":"Open Phone here for iPhone calls and messages.";
                } else {
                    recoveryDetail.Text=IsClientClosed(selected)?"Use + to open a saved account or create a new one.":pending?"Waiting for the desktop window. First-time setup or sign-in can take a little longer.":failed?error:"Open this client here. Your saved account and login are retained.";
                }
                retryAction.Text=pending?"Check again":failed?"Retry":"Open client";retryAction.Visible=!IsClientClosed(selected);
                restartAction.Visible=CanManageAccount(selected)&&!IsClientClosed(selected);recoveryPanel.BringToFront();
            }
            restartItem.Visible=CanManageAccount(selected)&&!IsClientClosed(selected);
        }
        bool CanManageAccount(int index){return IsDiscordClient(index)&&profiles[index]!=null&&!profiles[index].Removed&&!String.IsNullOrEmpty(profiles[index].InstanceId);}
        void CheckConnectionHealth() {
            for(int i=0;i<clients.Count;i++) {
                if(IsClientClosed(i)||IsVaultClient(i)||IsNotesClient(i))continue;
                if(clients[i]==null && deadlines[i]!=DateTime.MinValue && deadlines[i]<DateTime.Now) {
                    if(IsBlueDialClient(i))connectionErrors[i]="Phone has not opened its main window. Run Start Phone.cmd from its folder, then choose Retry.";
                    else connectionErrors[i]=IsMailClient(i)?"Mailspring has not shown its inbox yet. If its account setup window is open, finish adding your account there; this tab picks up the inbox automatically.":"Discord did not provide a usable window in time. Retry, or restart this account. Your login data is retained.";
                    deadlines[i]=DateTime.MinValue;
                }
                DateTime since;
                if(i!=selected||!CanManageAccount(i)||clients[i]==null||!connectedAt.TryGetValue(i,out since)||DateTime.UtcNow-since<TimeSpan.FromSeconds(45))continue;
                if(WindowCaption(new IntPtr(clients[i].Handle)).Length>0)continue;
                // The tab strip is owned by this window; take it back before the window is released.
                var saved=clients[i];clients[i]=null;connectedAt.Remove(i);ReownHeader();saved.Restore(false);PersistClients();deadlines[i]=DateTime.MinValue;
                connectionErrors[i]="Discord opened a window but did not finish loading. Retry or restart this account to recover.";
            }
        }
        async Task StopAccountProcess(int index) {
            var p=profiles[index];int pid=p.InstanceProcessId;long start=p.InstanceProcessStartUtcTicks;
            if(p.Phoenix) {
                // The account's own app folder identifies its processes, so a second copy is stopped too. No polite
                // close first: Phoenix only hides on WM_CLOSE, and a hung one would hold the dock.
                foreach(int id in PhoenixProcessIds(p)) {
                    try{using(var process=Process.GetProcessById(id)){process.Kill();await Task.Run(()=>process.WaitForExit(3000));}}
                    catch(ArgumentException){}catch(InvalidOperationException){} // already gone
                }
                ForgetPhoenixLaunch(p);return;
            }
            if(!IsIsolatedProcess(p,pid))return;
            using(var process=Process.GetProcessById(pid)) {
                process.CloseMainWindow();await Task.Delay(600);
                if(IsIsolatedProcess(p,pid)&&p.InstanceProcessStartUtcTicks==start){process.Kill();await Task.Run(()=>process.WaitForExit(3000));}
            }
        }
        // Closing a tab makes window calls that wait for the app. A hung Discord never answers, which froze the
        // dock and queued every click made meanwhile, so stop a hung one before its tab is closed.
        async Task StopIfHung(int index) {
            if(profiles[index].Phoenix && clients[index]!=null && !IsResponsive(new IntPtr(clients[index].Handle))) await StopAccountProcess(index);
        }
        async void RestartAccount(int index) {
            if(!CanManageAccount(index))return;
            if(!PolishDialog.Confirm(this,"Restart account","Restart "+ClientLabel(index)+"? Your saved login and account data will be kept.","Restart"))return;
            try{await StopIfHung(index);if(IsDisposed||closing)return;CloseClient(index,false);await StopAccountProcess(index);if(IsDisposed||closing)return;connectionErrors.Remove(index);OpenClientTab(index);}catch(Exception error){Storage.Log(error);connectionErrors[index]="The account could not be restarted. Try again.";UpdateChrome();}
        }
        async void QuitAccount(int index) {
            if(!CanManageAccount(index)||!PolishDialog.Confirm(this,"Quit Discord","Quit "+ClientLabel(index)+" completely? You can reopen the saved account later.","Quit client"))return;
            try{await StopIfHung(index);if(IsDisposed||closing)return;CloseClient(index);await StopAccountProcess(index);}catch(Exception error){Storage.Log(error);MessageBox.Show(this,"Discord could not be stopped. Try again from the account manager.","Quit client");}
        }
        void NormalizePinnedOrder(){var order=tabOrder.OrderByDescending(i=>i!=1&&profiles[i]!=null&&profiles[i].Pinned).ToList();tabOrder.Clear();tabOrder.AddRange(order);}
        void ShowAccountManager() {
            editingLabel=true;try{using(var d=CreateAccountManager())d.ShowDialog(this);}finally{editingLabel=false;}
        }
        PolishDialog CreateAccountManager() {
            var d=new PolishDialog("Saved Discord accounts",760,540);
                var hint=new Label {Text="Closing a tab keeps its login. Quit stops the client. Remove hides the saved account; its files stay on this device.",Dock=DockStyle.Top,Height=48,ForeColor=Chrome.Color("#b8b2a8")};d.Body.Controls.Add(hint);
                var list=new ListBox {Dock=DockStyle.Fill,BorderStyle=BorderStyle.None,BackColor=Chrome.Color("#22211e"),ForeColor=ForeColor,DrawMode=DrawMode.OwnerDrawFixed,ItemHeight=58,IntegralHeight=false};
                var search=new TextBox {Dock=DockStyle.Fill,BackColor=Chrome.Color("#22211e"),ForeColor=ForeColor,BorderStyle=BorderStyle.None,AccessibleName="Search saved accounts"};
                var searchFrame=new VaultCard {Dock=DockStyle.Top,Height=44,Padding=new Padding(12),Fill=Chrome.Color("#22211e"),Stroke=Chrome.Color("#22211e")};searchFrame.Controls.Add(search);search.HandleCreated+=(s,e)=>SetSearchCue(search.Handle,0x1501,new IntPtr(1),"Search saved accounts");
                var controls=new FlowLayoutPanel {Dock=DockStyle.Bottom,Height=140,Padding=new Padding(0,12,0,0)};
                Action<int> refresh=keep=>{list.Items.Clear();foreach(int i in tabOrder.Where(CanManageAccount).Where(i=>profiles[i].Name.IndexOf(search.Text,StringComparison.CurrentCultureIgnoreCase)>=0))list.Items.Add(i);if(list.Items.Count>0)list.SelectedIndex=Math.Max(0,list.Items.IndexOf(keep));};
                Func<int> pick=()=>list.SelectedItem==null?-1:(int)list.SelectedItem;
                list.DrawItem+=(s,e)=>{PolishDialog.PaintListRow(e,Chrome.Color("#22211e"));if(e.Index<0)return;int i=(int)list.Items[e.Index];var p=profiles[i];var bounds=e.Bounds;Color tint=AccountAccent(p);using(var brush=new SolidBrush(tint.IsEmpty?Chrome.Color("#d97757"):tint))e.Graphics.FillEllipse(brush,bounds.Left+12,bounds.Top+23,8,8);TextRenderer.DrawText(e.Graphics,ClientLabel(i),d.Font,new Rectangle(bounds.Left+32,bounds.Top+7,bounds.Width-40,24),ForeColor,TextFormatFlags.EndEllipsis);string state=(IsClientClosed(i)?"Tab closed":clients[i]!=null?"Connected":"Not connected")+"  |  "+(!p.LaunchAtStartup?"Manual startup":p.StartupConfigured?"Opens at startup":"Restore last session")+(p.Pinned?"  |  Pinned":"");TextRenderer.DrawText(e.Graphics,state,d.Font,new Rectangle(bounds.Left+32,bounds.Top+31,bounds.Width-40,22),Chrome.Color("#b8b2a8"),TextFormatFlags.EndEllipsis);};
                controls.Controls.Add(PolishDialog.ActionButton("Open account",()=>{int i=pick();if(i<0)return;OpenClientTab(i);d.Close();},true));
                controls.Controls.Add(PolishDialog.ActionButton("Close tab",()=>{int i=pick();if(i>=0){CloseClient(i);refresh(i);}}));
                controls.Controls.Add(PolishDialog.ActionButton("Quit client",()=>{int i=pick();if(i>=0){QuitAccount(i);d.Close();}}));
                controls.Controls.Add(PolishDialog.ActionButton("Rename",()=>{int i=pick();if(i<0)return;using(var rename=new RenameDialog(profiles[i].Name,1)){if(rename.ShowDialog(d)==DialogResult.OK){profiles[i].Name=rename.AccountName;SavePreferences();UpdateChrome();refresh(i);}}}));
                VaultButton startupMode=null;startupMode=PolishDialog.ActionButton("Startup mode",()=>ShowStartupMenu(startupMode,pick(),refresh));controls.Controls.Add(startupMode);
                controls.Controls.Add(PolishDialog.ActionButton("Pin / unpin",()=>{int i=pick();if(i<0)return;profiles[i].Pinned=!profiles[i].Pinned;NormalizePinnedOrder();SavePreferences();LayoutChrome();UpdateChrome();refresh(i);}));
                VaultButton colorChoice=null;colorChoice=PolishDialog.ActionButton("Account color",()=>ShowColorMenu(colorChoice,pick(),refresh));controls.Controls.Add(colorChoice);
                controls.Controls.Add(PolishDialog.ActionButton("Move left",()=>MoveAccount(pick(),-1,refresh)));
                controls.Controls.Add(PolishDialog.ActionButton("Move right",()=>MoveAccount(pick(),1,refresh)));
                controls.Controls.Add(PolishDialog.ActionButton("Remove saved",()=>{int i=pick();if(i<0||!PolishDialog.Confirm(d,"Remove saved account","Remove "+ClientLabel(i)+" from the account list? Its data folder will remain on this device.","Remove"))return;CloseClient(i,false);profiles[i].Removed=true;SavePreferences();LayoutChrome();UpdateChrome();refresh(-1);}));
                controls.Controls.Add(PolishDialog.ActionButton("App settings",()=>ShowAppSettings()));
                d.Body.Controls.Add(list);d.Body.Controls.Add(searchFrame);d.Body.Controls.Add(controls);list.BringToFront();search.TextChanged+=(s,e)=>refresh(pick());refresh(-1);return d;
        }
        void ShowStartupMenu(Control anchor,int index,Action<int> refresh) {
            if(index<0)return;var p=profiles[index];var popup=new ModernMenu();
            string[] labels={"Restore last session","Always open at startup","Open manually"};
            for(int i=0;i<labels.Length;i++){int mode=i;var item=new ToolStripMenuItem(labels[i]) {Checked=i==0?p.LaunchAtStartup&&!p.StartupConfigured:i==1?p.LaunchAtStartup&&p.StartupConfigured:!p.LaunchAtStartup};item.Click+=(s,e)=>{p.LaunchAtStartup=mode!=2;p.StartupConfigured=mode!=0;SavePreferences();refresh(index);};popup.Items.Add(item);}
            popup.Closed+=(s,e)=>popup.Dispose();popup.Show(anchor,new Point(0,anchor.Height));
        }
        void ShowColorMenu(Control anchor,int index,Action<int> refresh) {
            if(index<0)return;var popup=new ModernMenu();string[] labels={"Default","Purple","Green","Amber","Pink","Blue"};
            for(int i=0;i<AccountColors.Length;i++){string color=AccountColors[i];var item=new ToolStripMenuItem(labels[i]) {Checked=String.Equals(profiles[index].Accent??"",color,StringComparison.OrdinalIgnoreCase)};item.Click+=(s,e)=>{profiles[index].Accent=color;SavePreferences();UpdateChrome();refresh(index);};popup.Items.Add(item);}
            popup.Closed+=(s,e)=>popup.Dispose();popup.Show(anchor,new Point(0,anchor.Height));
        }
        void MoveAccount(int index,int direction,Action<int> refresh){if(index<0)return;var accounts=tabOrder.Where(CanManageAccount).ToList();int position=accounts.IndexOf(index),target=position+direction;if(position<0||target<0||target>=accounts.Count)return;int insertion=tabOrder.IndexOf(accounts[target]);tabOrder.Remove(index);tabOrder.Insert(insertion,index);NormalizePinnedOrder();LayoutChrome();SavePreferences();refresh(index);}
        static Color AccountAccent(DiscordProfile p){try{return String.IsNullOrEmpty(p.Accent)?Color.Empty:Chrome.Color(p.Accent);}catch{return Color.Empty;}}
        void HideToTray(){if(closing)return;if(vault!=null)vault.LockVault();foreach(var client in clients.Where(c=>c!=null))Native.ShowWindow(new IntPtr(client.Handle),0);header.Hide();Hide();tray.Visible=true;}
        void RestoreFromTray(){Show();WindowState=FormWindowState.Normal;tray.Visible=preferences.HideTaskbarButton;SelectClient(selected);Fit();Native.SetForegroundWindow(Handle);QueueClientInputReset();}
        public static void SetWindowsStartup(bool enabled) {
            using(var key=Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run")) {
                if(enabled)key.SetValue("MessengerDock","\""+Application.ExecutablePath+"\"");else key.DeleteValue("MessengerDock",false);
            }
        }
        [ComImport,Guid("56FDF342-FD6D-11d0-958A-006097C9A090"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface ITaskbarList {void HrInit();void AddTab(IntPtr window);void DeleteTab(IntPtr window);void ActivateTab(IntPtr window);void SetActiveAlt(IntPtr window);}
        ITaskbarList taskbar;bool taskbarButtonHidden;
        // Windows re-adds a removed taskbar button after some shell events, so
        // the poll loop reapplies the hidden state. The tray icon stays visible
        // while the button is hidden so the dock is always reachable.
        void ApplyTaskbarButton() {
            if(!IsHandleCreated||!Visible||(!preferences.HideTaskbarButton&&!taskbarButtonHidden))return;
            try {
                if(taskbar==null){taskbar=(ITaskbarList)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("56FDF344-FD6D-11d0-958A-006097C9A090")));taskbar.HrInit();}
                if(preferences.HideTaskbarButton){taskbar.DeleteTab(Handle);taskbarButtonHidden=true;}
                else{taskbar.AddTab(Handle);taskbarButtonHidden=false;}
            } catch(Exception error){Storage.Log(error);taskbar=null;}
        }
        void ShowAppSettings() {
            using(var d=new PolishDialog("App settings",500,380)) {
                var options=new FlowLayoutPanel {Dock=DockStyle.Fill,FlowDirection=FlowDirection.TopDown,WrapContents=false};
                var closeTray=new CheckBox {Text="Close button minimizes to the tray",AutoSize=true,Checked=preferences.CloseToTray,Margin=new Padding(0,4,0,14)};
                var minimizeTray=new CheckBox {Text="Hide in the tray when minimized",AutoSize=true,Checked=preferences.MinimizeToTray,Margin=new Padding(0,4,0,14)};
                var startup=new CheckBox {Text="Start Messenger Dock with Windows",AutoSize=true,Checked=preferences.StartWithWindows,Margin=new Padding(0,4,0,14)};
                var hideButton=new CheckBox {Text="Hide the taskbar button (use the tray icon instead)",AutoSize=true,Checked=preferences.HideTaskbarButton,Margin=new Padding(0,4,0,14)};
                options.Controls.Add(closeTray);options.Controls.Add(minimizeTray);options.Controls.Add(hideButton);options.Controls.Add(startup);
                options.Controls.Add(new Label {Text="Choose which accounts launch in Manage accounts.\nExit is always available from the tray or title-bar menu.",AutoSize=true,ForeColor=Chrome.Color("#b8b2a8"),Margin=new Padding(0,8,0,18)});
                options.Controls.Add(PolishDialog.ActionButton("Save settings",()=>{try{if(startup.Checked!=preferences.StartWithWindows)SetWindowsStartup(startup.Checked);preferences.StartWithWindows=startup.Checked;preferences.CloseToTray=closeTray.Checked;preferences.MinimizeToTray=minimizeTray.Checked;preferences.HideTaskbarButton=hideButton.Checked;if(tray!=null&&Visible)tray.Visible=preferences.HideTaskbarButton;ApplyTaskbarButton();SavePreferences();d.Close();}catch(Exception error){Storage.Log(error);MessageBox.Show(d,"Windows startup settings could not be saved. Other settings have not been changed.","App settings");}},true));d.Body.Controls.Add(options);d.ShowDialog(this);
            }
        }
    }
}
