using System;
using System.Drawing;
using System.Diagnostics;
using System.Text;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

// Independent of Messenger Dock: Scroll Lock works regardless of focused app.
internal sealed class PrivacyCover : Form {
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindow callback, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Rect rect);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder title, int count);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    delegate bool EnumWindow(IntPtr h, IntPtr data);
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int Left,Top,Right,Bottom;}
    internal Rectangle Target;
    static Rectangle DockBounds() {
        Rectangle result=Rectangle.Empty;
        string executable=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"MessengerDock.exe");
        EnumWindows((h,data)=>{
            if(!IsWindowVisible(h)||IsIconic(h))return true;
            var title=new StringBuilder(512);GetWindowText(h,title,title.Capacity);
            if(!title.ToString().EndsWith(" - Messenger Dock",StringComparison.Ordinal))return true;
            int pid;GetWindowThreadProcessId(h,out pid);
            try {using(var process=Process.GetProcessById(pid)) {
                if(!String.Equals(process.MainModule.FileName,executable,StringComparison.OrdinalIgnoreCase))return true;
            }}catch{return true;}
            Rect r;if(GetWindowRect(h,out r))result=Rectangle.FromLTRB(r.Left,r.Top,r.Right,r.Bottom);
            return result.IsEmpty;
        },IntPtr.Zero);
        return result;
    }
    internal PrivacyCover() {
        Text="Monitor Privacy Cover"; FormBorderStyle=FormBorderStyle.None;
        BackColor=Color.Black; ShowInTaskbar=false; StartPosition=FormStartPosition.Manual;
        AutoScaleMode=AutoScaleMode.None;
    }
    protected override bool ShowWithoutActivation {get{return true;}}
    protected override CreateParams CreateParams {get{var p=base.CreateParams;p.ExStyle|=0x08000080;return p;}}
    internal void RaiseCover() {
        Target=DockBounds();
        if(Target.IsEmpty){Hide();return;}
        if(!Visible) Show();
        // Follow only the dock, including its header, without changing focus.
        if(!SetWindowPos(Handle,new IntPtr(-1),Target.X,Target.Y,Target.Width,Target.Height,0x0050))
            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
    }
}
internal sealed class PrivacyKeys : NativeWindow, IDisposable {
    [DllImport("user32.dll",SetLastError=true)] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint modifiers,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    internal static readonly string StatusPath=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"MonitorPrivacy.status");
    readonly PrivacyCover cover=new PrivacyCover();
    readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
    bool hidden;
    internal PrivacyKeys() {
        CreateHandle(new CreateParams {Caption="Monitor Privacy Hotkey",Parent=new IntPtr(-3)});
        if(!RegisterHotKey(Handle,1,0x4000,0x91))throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error(),"Scroll Lock hotkey could not be registered");
        timer.Interval=50;timer.Tick+=(s,e)=>{if(hidden)cover.RaiseCover();};timer.Start();
        WriteStatus();
    }
    void WriteStatus(){File.WriteAllText(StatusPath,"Scroll Lock registered; "+(hidden?"covered "+cover.Target:"visible")+Environment.NewLine);}
    internal void Toggle(){hidden=!hidden;if(hidden)cover.RaiseCover();else cover.Hide();WriteStatus();}
    protected override void WndProc(ref Message m){if(m.Msg==0x0312 && m.WParam.ToInt32()==1)Toggle();base.WndProc(ref m);}
    internal void SelfTest(){
        var foreground=GetForegroundWindow();Toggle();Application.DoEvents();
        if(!cover.Visible||cover.Bounds!=cover.Target||GetForegroundWindow()!=foreground)throw new Exception("Cover visibility, geometry or focus check failed");
        Toggle();Application.DoEvents();
        if(cover.Visible||GetForegroundWindow()!=foreground)throw new Exception("Uncover or focus restoration check failed");
        File.WriteAllText(StatusPath,"Self-test passed: hotkey registered, Messenger Dock covered, focus preserved, uncovered."+Environment.NewLine);
    }
    public void Dispose(){timer.Stop();timer.Dispose();UnregisterHotKey(Handle,1);cover.Dispose();DestroyHandle();}
}
internal static class PrivacyProgram {
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [STAThread] static void Main(string[] args){
        bool first;
        using(var mutex=new Mutex(true,"Local\\Pepsi.MonitorPrivacy",out first)){
            if(!first)return;
            try{
                SetProcessDpiAwarenessContext(new IntPtr(-4));Application.EnableVisualStyles();
                Application.ThreadException+=(s,e)=>{File.WriteAllText(Path.ChangeExtension(PrivacyKeys.StatusPath,"log"),e.Exception.ToString());Application.Exit();};
                using(var keys=new PrivacyKeys()){
                    if(args.Contains("--self-test")){keys.SelfTest();return;}
                    Application.Run();
                }
            }catch(Exception ex){File.WriteAllText(Path.ChangeExtension(PrivacyKeys.StatusPath,"log"),ex.ToString());Environment.ExitCode=1;}
        }
    }
}
