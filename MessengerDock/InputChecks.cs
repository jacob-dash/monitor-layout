using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using MessengerDock;

// Real HWND/focus/capture checks on a separate desktop; never sends input to
// the user's desktop or connects to installed messaging clients.
static class InputChecks {
    [DllImport("user32.dll", CharSet=CharSet.Unicode, SetLastError=true)] static extern IntPtr CreateDesktop(string name,IntPtr device,IntPtr mode,uint flags,uint access,IntPtr attributes);
    [DllImport("user32.dll")] static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("user32.dll")] static extern IntPtr GetFocus();
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr window,uint command);
    [DllImport("user32.dll")] static extern IntPtr GetCapture();
    [DllImport("user32.dll")] static extern IntPtr SetCapture(IntPtr window);
    [DllImport("gdi32.dll")] static extern int GetRgnBox(IntPtr region,out Native.Rect bounds);
    [DllImport("gdi32.dll")] static extern bool PtInRegion(IntPtr region,int x,int y);
    static void CheckHeaderBoundary(TestDock dock,IntPtr client) {
        var viewport=(Control)Field(dock,"viewport"); Native.Rect outer,clipping=new Native.Rect();
        var region=Native.CreateRectRgn(0,0,0,0);
        try {
            bool parentClipped=(Native.GetStyle(client,-16).ToInt64()&0x40000000L)!=0 && Native.GetParent(client)==dock.Handle;
            if(parentClipped) {
                Assert((Native.GetStyle(client,-16).ToInt64()&0x40000000L)!=0,"Contained compositor is not a native child");
                Assert(Native.GetAncestor(client,2)==dock.Handle,"Contained compositor escaped the host window hierarchy");
            } else {
                Assert(Native.GetWindowRgn(client,region)!=0 && GetRgnBox(region,out clipping)!=0,"Client has no clip region");
                Native.GetWindowRect(client,out outer);
                var visible=viewport.RectangleToScreen(viewport.ClientRectangle);
                Assert(outer.Top+clipping.Top==visible.Top,"Native client overlaps the shared title bar");
                Assert(outer.Left+clipping.Left==visible.Left && outer.Left+clipping.Right==visible.Right && outer.Top+clipping.Bottom==visible.Bottom,"Expanded native content escapes the viewport or leaves an uncovered edge");
                Assert(PtInRegion(region,clipping.Left,clipping.Bottom-1) && PtInRegion(region,clipping.Right-1,clipping.Bottom-1),"Client content corners are unnecessarily clipped");
                Assert(PtInRegion(region,(clipping.Left+clipping.Right)/2,clipping.Bottom-1),"Client crop removed the bottom content edge");
            }
            Native.GetWindowRect(client,out outer);
            var panel=viewport.RectangleToScreen(viewport.ClientRectangle);
            Assert(outer.Left<=panel.Left && outer.Right>=panel.Right && outer.Top<=panel.Top && outer.Bottom>=panel.Bottom,"Native surface does not cover its clipping parent");
        } finally { Native.DeleteObject(region); }
        Assert(Native.GetStyle(((Form)Field(dock,"header")).Handle,-8)==((Native.GetStyle(client,-16).ToInt64()&0x40000000L)!=0?dock.Handle:client),"Shared header has the wrong compositor owner");
        var header=(Form)Field(dock,"header");
        var headerRegion=Native.CreateRectRgn(0,0,0,0);
        try {
            Assert(Native.GetWindowRgn(header.Handle,headerRegion)!=0,"Header has no fitted region");
            Assert(PtInRegion(headerRegion,0,0) && PtInRegion(headerRegion,header.Width-1,0),"Header does not fill the top corners");
            Assert(PtInRegion(headerRegion,header.Width/2,0),"Header removed the top content edge");
        } finally { Native.DeleteObject(headerRegion); }
        var inside=dock.RectangleToScreen(dock.ClientRectangle);
        var content=viewport.RectangleToScreen(viewport.ClientRectangle);
        var visibleHeader=header.RectangleToScreen(header.ClientRectangle);
        Assert(visibleHeader.Left==inside.Left+dock.Padding.Left && visibleHeader.Right==inside.Right-dock.Padding.Right && visibleHeader.Top==inside.Top+dock.Padding.Top,"Header does not sit inside the complete outer frame");
        Assert(content.Left==visibleHeader.Left && content.Right==visibleHeader.Right && content.Top==visibleHeader.Bottom && content.Bottom==inside.Bottom-dock.Padding.Bottom,"Client does not sit inside the complete outer frame");
        Assert(dock.Padding==Padding.Empty,"Decorative outer padding remains");
        Assert(header.TopLevel && (Native.GetStyle(header.Handle,-16).ToInt64()&0x40000000L)==0,"Header entered Chromium child composition and can occlude or freeze native clients");

    }
    class TestDock : DockForm {
        public TestDock() : base(new Preferences {PasswordsEnabled=false,MailEnabled=false,T3Enabled=false,DonutEnabled=false,NotesEnabled=false,BlueDialEnabled=false,WebTabsEnabled=false,DiscordProfiles=new List<DiscordProfile>{new DiscordProfile {Name="Test",Executable="Missing.exe",TitleBarHeightDip=32}}}) {}
        // Skip production startup: no watchdog, hotkeys or real client discovery.
        protected override void OnShown(EventArgs e) {}
        // Noninteractive desktops have no system foreground window. Exercise
        // the same guard against the actual focused HWND's root there.
        protected override IntPtr GestureForegroundWindow() {
            var foreground=base.GestureForegroundWindow();
            return foreground!=IntPtr.Zero?foreground:Native.GetAncestor(GetFocus(),2);
        }
        public void OwnerActivated() { OnActivated(EventArgs.Empty); }
    }
    static object Field(object obj,string name) { return typeof(DockForm).GetField(name,BindingFlags.Instance|BindingFlags.NonPublic).GetValue(obj); }
    static void Call(object obj,string name,params object[] args) { typeof(DockForm).GetMethod(name,BindingFlags.Instance|BindingFlags.NonPublic).Invoke(obj,args); }
    static void Assert(bool value,string message) { if(!value) throw new Exception(message); }
    static void Pump(int ms) { var clock=Stopwatch.StartNew(); while(clock.ElapsedMilliseconds<ms) { Application.DoEvents(); Thread.Sleep(10); } }
    static void CheckEditor(TestDock dock,Form window,TextBox editor,string scenario) {
        window.Activate(); editor.Focus(); editor.Select(3,12); SetCapture(editor.Handle);
        Assert(GetFocus()==editor.Handle,scenario+": editor did not receive keyboard focus");
        for(int i=0;i<5;i++) {
            dock.OwnerActivated(); Call(dock,"Poll"); Pump(100);
            Assert(GetFocus()==editor.Handle,scenario+": dock changed keyboard focus");
            Assert(GetCapture()==editor.Handle,scenario+": dock released mouse capture");
            Assert(editor.SelectionStart==3 && editor.SelectionLength==12,scenario+": dock changed text selection");
        }
        Native.ReleaseCapture();
    }
    [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct StartupInfo {
        public int Size; public string Reserved,Desktop,Title; public int X,Y,Width,Height,Columns,Rows,Fill,Flags; public short Show,ReservedSize; public IntPtr ReservedPointer,Input,Output,Error;
    }
    [StructLayout(LayoutKind.Sequential)] struct ProcessInfo { public IntPtr Process,Thread; public int Pid,Tid; }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern bool CreateProcess(string app,string command,IntPtr processSecurity,IntPtr threadSecurity,bool inherit,uint flags,IntPtr environment,string directory,ref StartupInfo startup,out ProcessInfo process);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(IntPtr handle,uint milliseconds);
    [DllImport("kernel32.dll")] static extern bool GetExitCodeProcess(IntPtr handle,out uint code);
    [STAThread] static void Main(string[] args) {
        if(args.Length>0) { RunWindows(); return; }
        string name="MessengerDock-input-check-"+Guid.NewGuid().ToString("N");
        var desktop=CreateDesktop(name,IntPtr.Zero,IntPtr.Zero,0,0x10000000,IntPtr.Zero);
        Assert(desktop!=IntPtr.Zero,"Cannot create isolated input desktop: "+Marshal.GetLastWin32Error());
        try {
            var startup=new StartupInfo {Size=Marshal.SizeOf(typeof(StartupInfo)),Desktop=name}; ProcessInfo child;
            string exe=Assembly.GetExecutingAssembly().Location;
            Assert(CreateProcess(exe,"\""+exe+"\" --desktop-worker",IntPtr.Zero,IntPtr.Zero,true,0,IntPtr.Zero,null,ref startup,out child),"Cannot start private desktop check: "+Marshal.GetLastWin32Error());
            try {
                Assert(WaitForSingleObject(child.Process,30000)==0,"Private input check timed out");
                uint code; Assert(GetExitCodeProcess(child.Process,out code) && code==0,"Private input check failed: "+code);
            } finally { CloseHandle(child.Thread); CloseHandle(child.Process); }
        } finally { CloseDesktop(desktop); }
    }
    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    static void RunWindows() {
            Native.SetProcessDpiAwarenessContext(new IntPtr(-4)); Application.EnableVisualStyles();
            using(var dock=new TestDock()) using(var client=new Form()) using(var external=new Form()) {
                var clientEdit=new TextBox {Text="Select and keep this text while dragging",Dock=DockStyle.Fill,Multiline=true};
                var externalEdit=new TextBox {Text=clientEdit.Text,Dock=DockStyle.Fill,Multiline=true};
                client.Controls.Add(clientEdit); external.Controls.Add(externalEdit);
                dock.Show(); client.Show(); external.Show();
                var attached=(List<SavedClient>)Field(dock,"clients");
                var placement=new Native.Placement {Length=Marshal.SizeOf(typeof(Native.Placement))};
                Native.GetWindowPlacement(client.Handle,ref placement);
                var savedClient=new SavedClient {Handle=client.Handle.ToInt64(),ProcessId=Process.GetCurrentProcess().Id,Executable=Native.Exe(client.Handle),TitleAttempts=3,Style=Native.GetStyle(client.Handle,-16).ToInt64(),ExStyle=Native.GetStyle(client.Handle,-20).ToInt64(),Placement=placement};
                savedClient.CaptureFrame(); attached[0]=savedClient;
                Native.SetStyle(client.Handle,-8,dock.Handle);
                Call(dock,"Fit");
                var sharedHeader=(Form)Field(dock,"header"); var headerBounds=sharedHeader.RectangleToScreen(sharedHeader.ClientRectangle);
                CheckHeaderBoundary(dock,client.Handle);
                Assert(savedClient.IsHostedByRunningDock(),"An old crash watchdog can restore a client already attached to a live dock");
                Assert((Native.GetStyle(client.Handle,-16).ToInt64()&0x40000000L)==0,"Discord is still reparented into the host and can lose its compositor on reopen");
                // Completing the initially selected attachment must refresh
                // renderer input even though the selected index never changes.
                dock.Activate(); clientEdit.Focus(); clientEdit.Select(2,5);
                int startupFocusTransitions=0;
                EventHandler startupFocused=(sender,e)=>startupFocusTransitions++;
                clientEdit.GotFocus+=startupFocused;
                Call(dock,"FinishClientAttachment",0); Pump(100);
                Assert(startupFocusTransitions>0,"Initial selected attachment did not initialize native input");
                Assert(GetFocus()==clientEdit.Handle,"Initial attachment lost the original editor");
                string startupExpected=clientEdit.Text.Remove(2,5).Insert(2,"!");
                Native.SendMessage(GetFocus(),0x0102,new IntPtr((int)'!'),IntPtr.Zero);
                Assert(clientEdit.Text==startupExpected,"Initial client cannot type without a tab switch");
                int beforeInactiveAttach=startupFocusTransitions;
                Call(dock,"FinishClientAttachment",1); Pump(60);
                Assert(startupFocusTransitions==beforeInactiveAttach,"Inactive attachment unnecessarily reset active editor input");
                external.Activate(); externalEdit.Focus(); externalEdit.Select(3,12); SetCapture(externalEdit.Handle);
                Call(dock,"FinishClientAttachment",0); Pump(100);
                Assert(GetFocus()==externalEdit.Handle && GetCapture()==externalEdit.Handle,"Delayed initial attachment stole another app's input");
                Assert(externalEdit.SelectionLength==12,"Delayed initial attachment cleared unrelated selection"); Native.ReleaseCapture();
                clientEdit.GotFocus-=startupFocused;
                var originalSize=dock.Size;
                foreach(var size in new[]{new Size(1000,700),new Size(800,500),originalSize}) {
                    dock.Size=size; Call(dock,"Fit");
                    CheckHeaderBoundary(dock,client.Handle);
                }
                using(var telegram=new Form()) {
                    // Qt uses an owned WS_POPUP window. GetParent returns its
                    // owner too, so it must not be mistaken for a native child.
                    Native.SetStyle(telegram.Handle,-16,new IntPtr(Native.GetStyle(telegram.Handle,-16).ToInt64()|0x80000000L));
                    Native.SetStyle(telegram.Handle,-8,dock.Handle);
                    attached[1]=new SavedClient {Handle=telegram.Handle.ToInt64(),NativeTitleDip=24};
                    Call(dock,"SelectClient",1); Pump(50); CheckHeaderBoundary(dock,telegram.Handle);
                    Assert(!Native.IsWindowVisible(client.Handle),"Inactive Discord child remained visible behind Telegram");
                    Assert(sharedHeader.RectangleToScreen(sharedHeader.ClientRectangle)==headerBounds,"Telegram changed shared title bar size or position");
                    Call(dock,"SelectClient",0); Pump(50);
                    Assert(Native.IsWindowVisible(client.Handle) && !Native.IsWindowVisible(telegram.Handle),"Tab switch did not restore Discord and hide Telegram");
                    CheckHeaderBoundary(dock,client.Handle);
                    attached[1]=null;
                }
                // Modal dismissal must preserve the header's correct owner
                // after both saving and cancelling.
                foreach(var result in new[]{DialogResult.OK,DialogResult.Cancel}) {
                    using(var dialog=new RenameDialog("Test",1f))
                    using(var dismiss=new System.Windows.Forms.Timer {Interval=100}) {
                        dismiss.Tick+=(s,e)=>{ dismiss.Stop(); dialog.DialogResult=result; dialog.Close(); };
                        dialog.Shown+=(s,e)=>dismiss.Start();
                        Assert(dialog.ShowDialog(dock)==result,"Rename dialog did not return expected result");
                    }
                    Call(dock,"UpdateChrome"); client.Activate(); Pump(150);
                    CheckHeaderBoundary(dock,client.Handle);
                    Assert(sharedHeader.Visible && sharedHeader.RectangleToScreen(sharedHeader.ClientRectangle)==headerBounds,"Rename dismissal hid or resized the shared header");
                }
                // Exercise the actual Button window messages: focusing the root
                // HWND and then manually focusing the editor would hide this bug.
                var tabs=(List<TabButton>)Field(dock,"tabs");
                dock.Activate(); clientEdit.Focus(); clientEdit.Select(3,12);
                var originalEditorFocus=GetFocus();
                Assert(originalEditorFocus==clientEdit.Handle,"Drag setup did not focus native editor");
                Assert(Native.SendMessage(tabs[0].Handle,0x0021,sharedHeader.Handle,new IntPtr(0x02010001))==new IntPtr(3),"Tab mouse activation can deactivate the native client");
                Assert(!tabs[0].CanSelect,"Tab button can take keyboard focus during a mouse drag");
                // Keep persistence out of this private desktop check while using
                // the real drag handlers and capture lifecycle.
                var finishField=typeof(TabButton).GetField("ReorderFinished",BindingFlags.Instance|BindingFlags.NonPublic);
                var originalFinish=finishField.GetValue(tabs[0]); int finishedDrags=0;
                finishField.SetValue(tabs[0],new EventHandler((sender,e)=>{ finishedDrags++; Call(dock,"EndTabDrag"); }));
                try {
                    Native.SendMessage(tabs[0].Handle,0x0201,new IntPtr(1),new IntPtr((12<<16)|50));
                    Assert(GetFocus()==originalEditorFocus,"Mouse-down on tab stole native editor focus");
                    // The isolated desktop has no physically held mouse button;
                    // supply the matching drag event without desktop input.
                    tabs[0].Capture=true;
                    typeof(TabButton).GetMethod("OnMouseMove",BindingFlags.Instance|BindingFlags.NonPublic).Invoke(tabs[0],new object[]{new MouseEventArgs(MouseButtons.Left,0,250,12,0)});
                    Assert(GetFocus()==originalEditorFocus,"Moving tab stole native editor focus");
                    Native.SendMessage(tabs[0].Handle,0x0202,IntPtr.Zero,new IntPtr((12<<16)|50));
                    Pump(200);
                    Assert(finishedDrags==1,"Drag did not complete through native mouse messages");
                    Assert(GetFocus()==originalEditorFocus,"Dropping tab lost the exact native editor focus");
                    Assert(clientEdit.SelectionStart==3 && clientEdit.SelectionLength==12,"Tab drag changed editor selection");
                    string expected=clientEdit.Text.Remove(3,12).Insert(3,"!");
                    Native.SendMessage(GetFocus(),0x0102,new IntPtr((int)'!'),IntPtr.Zero);
                    Assert(clientEdit.Text==expected,"Editor cannot type immediately after drag without refocusing");
                } finally { finishField.SetValue(tabs[0],originalFinish); }
                // A completed interactive resize must deliver a genuine native
                // blur/focus pair even if USER32 still reports the same editor.
                // Merely checking GetFocus would miss Chromium's stale input state.
                int focusTransitions=0;
                clientEdit.GotFocus+=(sender,e)=>focusTransitions++;
                clientEdit.Focus(); clientEdit.Select(2,5);
                int transitionsBefore=focusTransitions;
                Native.SendMessage(dock.Handle,0x0231,IntPtr.Zero,IntPtr.Zero);
                dock.Size=new Size(dock.Width+40,dock.Height+20);
                Pump(40);
                Assert(focusTransitions==transitionsBefore,"Resizing refocused editor before release");
                Native.SendMessage(dock.Handle,0x0232,IntPtr.Zero,IntPtr.Zero);
                Pump(120);
                Assert(focusTransitions>transitionsBefore,"Resize completion did not deliver fresh native focus");
                Assert(GetFocus()==clientEdit.Handle,"Resize did not return input to the original editor");
                string resizeExpected=clientEdit.Text.Remove(2,5).Insert(2,"?");
                Native.SendMessage(GetFocus(),0x0102,new IntPtr((int)'?'),IntPtr.Zero);
                Assert(clientEdit.Text==resizeExpected,"Cannot type after resize without switching tabs or refocusing");
                // Simulate Electron applying a maximized saved placement after
                // attachment. Poll must restore containment without tab changes.
                Native.SetStyle(client.Handle,-16,new IntPtr(Native.GetStyle(client.Handle,-16).ToInt64()|0x01000000L));
                Native.SetWindowPos(client.Handle,IntPtr.Zero,0,0,3840,2160,0x0010);
                Call(dock,"Poll");Pump(50);
                Assert((Native.GetStyle(client.Handle,-16).ToInt64()&0x01000000L)==0,"Late Electron maximize state survives inside the dock");
                CheckHeaderBoundary(dock,client.Handle);
                Assert(clientEdit.Text==resizeExpected,"Recovering from late maximize altered editor contents");
                // Tilers sometimes target the floating switcher. Its full-cell
                // resize must move the entire dock, retaining a compact header.
                Native.SetWindowPos(sharedHeader.Handle,IntPtr.Zero,80,80,1100,800,0x0010);
                Pump(120);
                Assert(dock.Width==1100 && dock.Height==800,"Grid resize of the header did not resize the whole dock");
                Assert(sharedHeader.Height<100,"Grid resize stretched the title bar over Discord");
                CheckHeaderBoundary(dock,client.Handle);

                external.Activate(); externalEdit.Focus(); externalEdit.Select(3,12); SetCapture(externalEdit.Handle);
                Native.SendMessage(dock.Handle,0x0231,IntPtr.Zero,IntPtr.Zero);
                Native.SendMessage(dock.Handle,0x0232,IntPtr.Zero,IntPtr.Zero);
                Pump(100);
                Assert(GetFocus()==externalEdit.Handle && GetCapture()==externalEdit.Handle,"Resize completion stole unrelated app input");
                Assert(externalEdit.SelectionLength==12,"Resize completion changed unrelated editor selection"); Native.ReleaseCapture();
                // An interrupted drag must not take input back from another app,
                // including when its settling animation and idle poll run later.
                external.Activate(); externalEdit.Focus(); externalEdit.Select(3,12); SetCapture(externalEdit.Handle);
                typeof(DockForm).GetField("draggingTab",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(dock,0);
                Call(dock,"EndTabDrag"); Call(dock,"AdvanceTabAnimation"); Call(dock,"Poll"); Pump(100);
                Assert(GetFocus()==externalEdit.Handle && GetCapture()==externalEdit.Handle,"Interrupted reorder stole another editor's focus or capture");
                Assert(externalEdit.SelectionLength==12,"Interrupted reorder cleared another editor's selection"); Native.ReleaseCapture();
                // Simulate Windows' real external-app activation sequence. An
                // ordinary OnActivated owner notification must remain harmless,
                // but returning from another app must refresh Chromium input.
                dock.Activate(); clientEdit.Focus(); clientEdit.Select(2,5);
                int activationFocusTransitions=0;
                EventHandler activatedEditor=(sender,e)=>activationFocusTransitions++;
                clientEdit.GotFocus+=activatedEditor;
                // The native top-level client now receives Windows activation
                // directly; a child client would receive it through the host.
                bool embedded=(Native.GetStyle(client.Handle,-16).ToInt64()&0x40000000L)!=0;
                var activationWindow=embedded?(Form)dock:client;
                Native.SendMessage(activationWindow.Handle,0x001C,IntPtr.Zero,IntPtr.Zero);
                external.Activate(); externalEdit.Focus();
                Native.SendMessage(activationWindow.Handle,0x001C,new IntPtr(1),IntPtr.Zero);
                activationWindow.Activate();
                Native.SendMessage(activationWindow.Handle,0x0006,new IntPtr(1),external.Handle);
                Assert(activationFocusTransitions>0,"Returning from another app did not restore native editor input");
                Assert(GetFocus()==clientEdit.Handle || GetFocus()==client.Handle,"Return activation left input on the host: focus="+GetFocus()+" client="+client.Handle+" editor="+clientEdit.Handle+" host="+dock.Handle+" visible="+Native.IsWindowVisible(client.Handle)+" iconic="+Native.IsIconic(client.Handle)+" enabled="+client.Enabled+" style="+Native.GetStyle(client.Handle,-16).ToInt64().ToString("X"));
                // Clicking the restored editor can begin a selection immediately.
                // No queued activation reset may interrupt that selection later.
                clientEdit.Focus(); clientEdit.Select(2,5); SetCapture(clientEdit.Handle);
                int completedActivationTransitions=activationFocusTransitions;
                Pump(120); Call(dock,"Poll"); Pump(60);
                Assert(GetFocus()==clientEdit.Handle && GetCapture()==clientEdit.Handle,"Activation interrupted a new mouse selection");
                Assert(activationFocusTransitions==completedActivationTransitions,"Activation scheduled a later editor reset");
                Assert(clientEdit.SelectionStart==2 && clientEdit.SelectionLength==5,"Activation cleared selected text"); Native.ReleaseCapture();
                string activationExpected=clientEdit.Text.Remove(2,5).Insert(2,"A");
                Native.SendMessage(GetFocus(),0x0102,new IntPtr((int)'A'),IntPtr.Zero);
                Assert(clientEdit.Text==activationExpected,"Cannot type after returning without switching tabs");
                clientEdit.GotFocus-=activatedEditor;
                CheckEditor(dock,client,clientEdit,"Native owned client");
                CheckEditor(dock,external,externalEdit,"Unrelated editor");
                // A host-process HWND in the discovery tree must never be
                // treated as a native client or invoke the header recursively.
                var navigation=(Button)Field(dock,"navigationBack"); int navigationClicks=0;
                navigation.Click+=(s,e)=>navigationClicks++;
                for(int i=0;i<5;i++) navigation.PerformClick();
                Pump(300);
                Assert(navigationClicks==5 && (int)Field(dock,"invokingDiscordControl")==0,"Navigation recursively invoked the dock header");
                CheckEditor(dock,external,externalEdit,"Editor after navigation clicks");
                // A client that closes or restarts itself takes the tab strip's owner with it. Windows then
                // leaves the strip unowned, and raising the dock hides its own tabs. The next poll repairs it.
                Native.SetStyle(sharedHeader.Handle,-8,IntPtr.Zero);
                Native.SetWindowPos(dock.Handle,IntPtr.Zero,0,0,0,0,0x0013); Pump(50);
                Call(dock,"Poll"); Pump(50);
                Assert(Native.GetStyle(sharedHeader.Handle,-8)==client.Handle,"An orphaned tab strip was not given back its owner");
                bool stripAbove=false; for(var below=GetWindow(sharedHeader.Handle,2);below!=IntPtr.Zero;below=GetWindow(below,2)) if(below==dock.Handle) stripAbove=true;
                Assert(stripAbove && sharedHeader.Visible,"An orphaned tab strip stayed hidden behind the dock");
                CheckEditor(dock,external,externalEdit,"Editor after the tab strip was repaired");
                Native.ShowWindow(client.Handle,6);
                external.Activate(); externalEdit.Focus(); externalEdit.Select(3,12); SetCapture(externalEdit.Handle);
                Call(dock,"Poll"); Pump(200);
                Assert(GetFocus()==externalEdit.Handle && GetCapture()==externalEdit.Handle,"Idle minimized-client restore stole editor focus/capture");
                Assert(externalEdit.SelectionLength==12,"Idle restore cleared selection"); Native.ReleaseCapture();
                dock.WindowState=FormWindowState.Minimized; Native.ShowWindow(client.Handle,6); Call(dock,"Poll");
                Assert(Native.IsIconic(client.Handle),"Idle polling restored a client while the dock was minimized");
                savedClient.Restore();
                Assert((Native.GetStyle(client.Handle,-16).ToInt64()&0x40000000L)==0 && Native.GetParent(client.Handle)==IntPtr.Zero,"Detaching Discord did not restore its original top-level window");
                attached[0]=null;
                // Avoid production shutdown recovery/persistence in this private test.
                typeof(DockForm).GetField("closing",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(dock,true);
                ((Form)Field(dock,"header")).Dispose();
            }
            Console.WriteLine("PASS: return from another application restores client input before mouse selection and schedules no delayed reset; initial selected attachment initializes input without switching tabs and respects unrelated applications; completed resize delivers fresh native focus and accepts typing immediately while respecting unrelated apps; tab dragging preserves the exact editor focus and selection, accepts typing without refocusing, and respects unrelated applications; header and native content fill the window without decorative padding or corner crops; rename save/cancel preserves header ownership, visibility and bounds; identical Discord/Telegram header bounds, header ownership follows the native window hierarchy, embedded Discord is clipped by the host, mixed child/owned tabs hide and restore correctly; host-process navigation requests cannot recurse into dock header, editors retain input after navigation; actual native editor focus, mouse capture and text selection survive repeated owner activation/polling; idle client restore preserves an unrelated editor; minimized dock keeps client minimized. All windows isolated from the user's desktop.");
    }
}
