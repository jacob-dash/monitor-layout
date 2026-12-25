using System;
using System.Collections.Generic;
using System.Drawing;
using System.Diagnostics;
using System.Text;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

// Black-out keys, independent of Messenger Dock and of whichever app has focus:
//   F14  Messenger Dock          F15  Stream Wall
//   F16  Market Wall             F17  every monitor
// No keyboard has these keys. The Stream Deck plugin (rust/src/bin/stream_deck.rs) posts their WM_HOTKEY to this
// window by number (1 to 4, the order below) instead of pressing them; its key names are the Key texts.
// Each key toggles its own cover. A cover follows its window while it moves and hides while the window is gone.
internal sealed class PrivacyCover : Form {
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
    internal Rectangle Target;
    readonly string hint;
    static readonly Font HintFont=new Font("Segoe UI",11f);
    static readonly Color HintColor=Color.FromArgb(84,84,84);
    internal PrivacyCover(string key) {
        Text="Monitor Privacy Cover"; FormBorderStyle=FormBorderStyle.None;
        BackColor=Color.Black; ShowInTaskbar=false; StartPosition=FormStartPosition.Manual;
        AutoScaleMode=AutoScaleMode.None;
        hint="Blacked out. Press \""+key.Replace("Hide","Show")+"\" on the Stream Deck to show it again.";
        SetStyle(ControlStyles.ResizeRedraw|ControlStyles.OptimizedDoubleBuffer|ControlStyles.AllPaintingInWmPaint|ControlStyles.UserPaint,true);
    }
    // One dim line says what this is and which key lifts it. A cover with nothing on it looked exactly like
    // a docked app that had stopped painting (Scroll Lock pressed by accident, 2026-12-09).
    protected override void OnPaint(PaintEventArgs e) {
        e.Graphics.Clear(Color.Black);
        TextRenderer.DrawText(e.Graphics,hint,HintFont,ClientRectangle,HintColor,Color.Black,
            TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix);
    }
    protected override bool ShowWithoutActivation {get{return true;}}
    // WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    protected override CreateParams CreateParams {get{var p=base.CreateParams;p.ExStyle|=0x08000088;return p;}}
    internal void Raise(Rectangle target) {
        Target=target;
        if(Target.IsEmpty){Hide();return;}
        if(!Visible) Show();
        // Above every other topmost window (the walls are topmost too), without taking focus.
        if(!SetWindowPos(Handle,new IntPtr(-1),Target.X,Target.Y,Target.Width,Target.Height,0x0050))
            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
    }
}
internal static class Targets {
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindow callback, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Rect rect);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder title, int count);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    delegate bool EnumWindow(IntPtr h, IntPtr data);
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int Left,Top,Right,Bottom;}
    // The first visible window whose title and program match.
    static Rectangle Find(Func<string,bool> title, Func<string,bool> program) {
        Rectangle result=Rectangle.Empty;
        EnumWindows((h,data)=>{
            if(!IsWindowVisible(h)||IsIconic(h))return true;
            var text=new StringBuilder(512);GetWindowText(h,text,text.Capacity);
            if(!title(text.ToString()))return true;
            int pid;GetWindowThreadProcessId(h,out pid);
            try {using(var process=Process.GetProcessById(pid)) {if(!program(process.MainModule.FileName))return true;}}catch{return true;}
            Rect r;if(GetWindowRect(h,out r))result=Rectangle.FromLTRB(r.Left,r.Top,r.Right,r.Bottom);
            return result.IsEmpty;
        },IntPtr.Zero);
        return result;
    }
    // By file name, not by folder: the dock is started through another path to this same folder (a junction),
    // and comparing whole paths then never matched, so the dock was never covered (2026-12-23).
    static bool DockProgram(string path) {return String.Equals(Path.GetFileName(path),"MessengerDock.exe",StringComparison.OrdinalIgnoreCase);}
    internal static Rectangle Dock() {
        return Find(t=>t.EndsWith(" - Messenger Dock",StringComparison.Ordinal),DockProgram);
    }
    static bool Python(string path) {var name=Path.GetFileName(path).ToLowerInvariant();return name=="pythonw.exe"||name=="python.exe";}
    internal static Rectangle StreamWall() {return Find(t=>t=="Stream Wall",Python);}
    internal static Rectangle MarketWall() {return Find(t=>t=="Market Wall",Python);}
}
internal sealed class PrivacyKeys : NativeWindow, IDisposable {
    [DllImport("user32.dll",SetLastError=true)] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint modifiers,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    internal static readonly string StatusPath=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"MonitorPrivacy.status");
    sealed class Zone {
        public string Name,Key; public uint VirtualKey; public Func<Rectangle[]> Targets;
        public bool On, Registered; public readonly List<PrivacyCover> Covers=new List<PrivacyCover>();
    }
    readonly List<Zone> zones=new List<Zone> {
        new Zone {Name="Messenger Dock",Key="Hide dock",VirtualKey=0x7D,Targets=()=>new[]{Targets.Dock()}},
        new Zone {Name="Stream Wall",Key="Hide streams",VirtualKey=0x7E,Targets=()=>new[]{Targets.StreamWall()}},
        new Zone {Name="Market Wall",Key="Hide wall",VirtualKey=0x7F,Targets=()=>new[]{Targets.MarketWall()}},
        new Zone {Name="every monitor",Key="Hide all",VirtualKey=0x80,Targets=()=>Screen.AllScreens.Select(s=>s.Bounds).ToArray()},
    };
    readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
    internal PrivacyKeys() {
        CreateHandle(new CreateParams {Caption="Monitor Privacy Hotkey",Parent=new IntPtr(-3)});
        for(int i=0;i<zones.Count;i++) zones[i].Registered=RegisterHotKey(Handle,i+1,0x4000,zones[i].VirtualKey);  // MOD_NOREPEAT
        if(!zones.Any(z=>z.Registered))throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error(),"No black-out key could be registered");
        timer.Interval=50;timer.Tick+=(s,e)=>{bool any=false;foreach(var z in zones)if(z.On){Raise(z);any=true;}if(any||written==null)WriteStatus();};timer.Start();
        WriteStatus();
    }
    static void Raise(Zone zone) {
        var targets=zone.Targets();
        while(zone.Covers.Count<targets.Length) zone.Covers.Add(new PrivacyCover(zone.Key));
        for(int i=0;i<zone.Covers.Count;i++) zone.Covers[i].Raise(i<targets.Length?targets[i]:Rectangle.Empty);
    }
    static void Lower(Zone zone) {foreach(var cover in zone.Covers)cover.Hide();}
    string written;
    void WriteStatus() {
        // "covered" only while a cover is really up: with nothing found to cover it says so.
        var text=String.Join(Environment.NewLine,zones.Select(z=>z.Key+" ("+z.Name+"): "+(!z.Registered?"NOT registered (another program holds the key)":z.On?z.Covers.Any(c=>c.Visible)?"covered":"on, but nothing to cover was found":"visible")))+Environment.NewLine;
        if(text==written)return;
        try{File.WriteAllText(StatusPath,text);written=text;}catch(IOException){written=null;}  // being read just now: again at the next tick
    }
    void Toggle(Zone zone){zone.On=!zone.On;if(zone.On)Raise(zone);else Lower(zone);WriteStatus();}
    protected override void WndProc(ref Message m){
        if(m.Msg==0x0312){int i=m.WParam.ToInt32()-1;if(i>=0&&i<zones.Count)Toggle(zones[i]);}
        base.WndProc(ref m);
    }
    internal void SelfTest(){
        var foreground=GetForegroundWindow();var report=new StringBuilder();
        foreach(var zone in zones){
            Toggle(zone);Application.DoEvents();
            var targets=zone.Targets().Where(t=>!t.IsEmpty).ToList();
            var shown=zone.Covers.Where(c=>c.Visible).Select(c=>c.Bounds).ToList();
            if(!targets.SequenceEqual(shown)||GetForegroundWindow()!=foreground)throw new Exception(zone.Key+": cover geometry or focus check failed");
            Toggle(zone);Application.DoEvents();
            if(zone.Covers.Any(c=>c.Visible)||GetForegroundWindow()!=foreground)throw new Exception(zone.Key+": uncover or focus check failed");
            report.AppendLine(zone.Key+" ("+zone.Name+"): "+(zone.Registered?"registered":"NOT registered")+", covered "+targets.Count+" area(s), uncovered, focus kept");
        }
        File.WriteAllText(StatusPath,"Self-test passed:"+Environment.NewLine+report);
    }
    public void Dispose(){
        timer.Stop();timer.Dispose();
        for(int i=0;i<zones.Count;i++)if(zones[i].Registered)UnregisterHotKey(Handle,i+1);
        foreach(var z in zones)foreach(var c in z.Covers)c.Dispose();
        DestroyHandle();
    }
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
