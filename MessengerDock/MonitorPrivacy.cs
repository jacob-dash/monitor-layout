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
    [DllImport("user32.dll",SetLastError=true)] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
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
        try {
            TextRenderer.DrawText(e.Graphics,hint,HintFont,ClientRectangle,HintColor,Color.Black,
                TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix);
        } catch(Exception) {}  // black without its line still covers
    }
    // Only its key lifts a cover: another program asking it to close (WM_CLOSE) is not heard.
    protected override void WndProc(ref Message m) {if(m.Msg!=0x0010)base.WndProc(ref m);}
    // WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    protected override CreateParams CreateParams {get{var p=base.CreateParams;p.ExStyle|=0x08000088;return p;}}
    // Shown, placed and hidden with one native call each. Form.Show would bring the cover up in front of every
    // other one first and only then let it be put in its place.
    internal bool Up {get{return IsHandleCreated&&IsWindowVisible(Handle);}}
    // Shows it over target, right under the window "after", without taking focus. False if Windows refused.
    internal bool Place(Rectangle target, IntPtr after) {
        return SetWindowPos(Handle,after,target.X,target.Y,target.Width,target.Height,0x0050);  // SWP_NOACTIVATE | SWP_SHOWWINDOW
    }
    internal void Lower() {
        if(Up) SetWindowPos(Handle,IntPtr.Zero,0,0,0,0,0x0097);  // SWP_HIDEWINDOW, nothing else changes
    }
}
internal sealed class Zone {
    public string Name,Key; public uint VirtualKey; public Func<Rectangle[]> Targets;
    public bool On, Registered, Failed; public readonly List<PrivacyCover> Covers=new List<PrivacyCover>();
}
// A window on the desktop: which one, and where.
internal struct Seen {public IntPtr Handle; public Rectangle Area;}
// The one owner of the covers' order. Each zone used to bring its own covers to the front, one zone after another,
// 20 times a second: with "Hide dock" and "Hide all" both on, the two covers changed places all the time and
// flickered (2026-12-28). Now the order is fixed, the last zone (every monitor) in front, and a cover that
// lies under a bigger one stays up there, so that lifting the bigger one uncovers nothing.
// Windows are only touched when a cover is missing, out of place, out of order, or has another window over it.
internal sealed class CoverStack {
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindow callback, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Edges rect);
    delegate bool EnumWindow(IntPtr h, IntPtr data);
    [StructLayout(LayoutKind.Sequential)] struct Edges {public int Left,Top,Right,Bottom;}
    static readonly IntPtr Topmost=new IntPtr(-1);
    readonly IList<Zone> zones;
    internal CoverStack(IList<Zone> zones) {this.zones=zones;}
    // How often the covers had to be put in place, and why Windows last refused (null when it did not).
    internal int Placings; internal string Refused;

    // The visible windows, front to back.
    internal static List<Seen> Desktop() {
        var windows=new List<Seen>();
        EnumWindows((h,data)=>{
            Edges r;
            if(IsWindowVisible(h)&&!IsIconic(h)&&GetWindowRect(h,out r))
                windows.Add(new Seen {Handle=h,Area=Rectangle.FromLTRB(r.Left,r.Top,r.Right,r.Bottom)});
            return true;
        },IntPtr.Zero);
        return windows;
    }
    // Whether the covers (front to back, each with the area it is to hide) lie as they should among these windows:
    // all there, in place, in order, and nothing but a cover in front of any of them. "ours" are all covers, also
    // those about to be lifted.
    internal static bool Settled(IList<Seen> covers, ICollection<IntPtr> ours, IEnumerable<Seen> desktop) {
        int next=0;
        foreach(var window in desktop) {
            if(next==covers.Count) return true;
            if(window.Handle==covers[next].Handle) {
                if(window.Area!=covers[next].Area) return false;
                next++;
            } else if(ours.Contains(window.Handle)) {
                for(int i=next+1;i<covers.Count;i++) if(covers[i].Handle==window.Handle) return false;
            } else {
                for(int i=next;i<covers.Count;i++) if(window.Area.IntersectsWith(covers[i].Area)) return false;
            }
        }
        return next==covers.Count;
    }
    // Covers what is to be covered, then lifts the rest: never the other way round, so nothing shows in between.
    internal void Arrange() {
        Refused=null;
        // A cover that was destroyed all the same is replaced: it would answer every later question with an error.
        foreach(var zone in zones) for(int i=0;i<zone.Covers.Count;i++) if(zone.Covers[i].IsDisposed) zone.Covers[i]=new PrivacyCover(zone.Key);
        var wanted=new List<PrivacyCover>(); var places=new List<Seen>();
        foreach(var zone in zones.Reverse()) {
            if(!zone.On) continue;
            var covers=new List<PrivacyCover>(); var areas=new List<Seen>();
            try {
                var targets=zone.Targets();
                while(zone.Covers.Count<targets.Length) zone.Covers.Add(new PrivacyCover(zone.Key));
                for(int i=0;i<targets.Length;i++) if(targets[i].Width>0&&targets[i].Height>0) {
                    areas.Add(new Seen {Handle=zone.Covers[i].Handle,Area=targets[i]}); covers.Add(zone.Covers[i]);
                }
                zone.Failed=false;
            } catch(Exception ex) {
                // One zone's trouble is its own: what it has up stays where it is, and the others are covered as ever.
                zone.Failed=true; Refused=zone.Key+": "+ex.Message;
                covers=zone.Covers.Where(c=>c.Up).ToList();
                areas=covers.Select(c=>new Seen {Handle=c.Handle,Area=c.Bounds}).ToList();
            }
            wanted.AddRange(covers); places.AddRange(areas);
        }
        var all=zones.SelectMany(z=>z.Covers).ToList();
        if(wanted.Count>0&&!Settled(places,new HashSet<IntPtr>(all.Where(c=>c.IsHandleCreated).Select(c=>c.Handle)),Desktop())) {
            Placings++;
            // The front one first, each next one right under it: no cover ever passes in front of one before it.
            var after=Topmost;
            for(int i=0;i<wanted.Count;i++) {
                if(wanted[i].Place(places[i].Area,after)) after=wanted[i].Handle;
                // Not a reason to stop: that would lift every cover. The next look, 50 ms on, tries again.
                else {
                    Refused=new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error()).Message;
                    zones.First(z=>z.Covers.Contains(wanted[i])).Failed=true;
                }
            }
        }
        if(Refused!=null) return;  // what is about to be lifted may be all that hides that area
        foreach(var cover in all) if(!wanted.Contains(cover)) cover.Lower();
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
    // Windows whose program was the right one for their title, and their process.
    static readonly Dictionary<IntPtr,int> right=new Dictionary<IntPtr,int>();
    // The first visible window whose title and program match.
    static Rectangle Find(Func<string,bool> title, Func<string,bool> program) {
        Rectangle result=Rectangle.Empty;
        EnumWindows((h,data)=>{
            if(!IsWindowVisible(h)||IsIconic(h))return true;
            var text=new StringBuilder(512);GetWindowText(h,text,text.Capacity);
            if(!title(text.ToString()))return true;
            int pid,known;GetWindowThreadProcessId(h,out pid);
            // Asked once per window: a question that failed now and then would lift the cover for a moment.
            if(!right.TryGetValue(h,out known)||known!=pid) {
                try {using(var process=Process.GetProcessById(pid)) {if(!program(process.MainModule.FileName))return true;}}catch{return true;}
                right[h]=pid;
            }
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
    readonly List<Zone> zones=new List<Zone> {
        new Zone {Name="Messenger Dock",Key="Hide dock",VirtualKey=0x7D,Targets=()=>new[]{Targets.Dock()}},
        new Zone {Name="Stream Wall",Key="Hide streams",VirtualKey=0x7E,Targets=()=>new[]{Targets.StreamWall()}},
        new Zone {Name="Market Wall",Key="Hide wall",VirtualKey=0x7F,Targets=()=>new[]{Targets.MarketWall()}},
        new Zone {Name="every monitor",Key="Hide all",VirtualKey=0x80,Targets=()=>Screen.AllScreens.Select(s=>s.Bounds).ToArray()},
    };
    readonly CoverStack stack;
    readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
    internal PrivacyKeys() {
        stack=new CoverStack(zones);
        CreateHandle(new CreateParams {Caption="Monitor Privacy Hotkey",Parent=new IntPtr(-3)});
        for(int i=0;i<zones.Count;i++) zones[i].Registered=RegisterHotKey(Handle,i+1,0x4000,zones[i].VirtualKey);  // MOD_NOREPEAT
        if(!zones.Any(z=>z.Registered))throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error(),"No black-out key could be registered");
        timer.Interval=50;timer.Tick+=(s,e)=>{bool any=zones.Any(z=>z.On);if(any)Arrange();if(any||written==null)WriteStatus();};timer.Start();
        WriteStatus();
    }
    string refused;
    void Arrange() {
        // An error must not end the helper: that would lift every cover. They stay as they are, and the next look tries again.
        string error;
        try{stack.Arrange();error=stack.Refused;}catch(Exception ex){error=ex.ToString();}
        if(error==refused)return;
        refused=error;
        if(refused!=null)try{File.WriteAllText(Path.ChangeExtension(StatusPath,"log"),DateTime.Now+" a cover could not be placed, trying on: "+refused);}catch(IOException){}catch(UnauthorizedAccessException){}
    }
    // What the Stream Deck's keys and the walls go by: "covered" just when a cover is really up.
    internal static string State(Zone z) {
        return z.Covers.Any(c=>c.Up)?"covered":!z.Registered?"NOT registered (another program holds the key)":z.On?z.Failed?"on, but could not be covered":"on, but nothing to cover was found":"visible";
    }
    string written;
    void WriteStatus() {
        var text=String.Join(Environment.NewLine,zones.Select(z=>z.Key+" ("+z.Name+"): "+State(z)))+Environment.NewLine;
        if(text==written)return;
        try{File.WriteAllText(StatusPath,text);written=text;}catch(IOException){written=null;}catch(UnauthorizedAccessException){written=null;}  // being read just now: again at the next tick
    }
    void Toggle(Zone zone){zone.On=!zone.On;Arrange();WriteStatus();}
    protected override void WndProc(ref Message m){
        if(m.Msg==0x0312){int i=m.WParam.ToInt32()-1;if(i>=0&&i<zones.Count)Toggle(zones[i]);}
        base.WndProc(ref m);
    }
    internal void SelfTest(){
        var foreground=GetForegroundWindow();var report=new StringBuilder();
        foreach(var zone in zones){
            Toggle(zone);Application.DoEvents();
            var targets=zone.Targets().Where(t=>!t.IsEmpty).ToList();
            var shown=zone.Covers.Where(c=>c.Up).Select(c=>c.Bounds).ToList();
            if(!targets.SequenceEqual(shown)||GetForegroundWindow()!=foreground)throw new Exception(zone.Key+": cover geometry or focus check failed");
            Toggle(zone);Application.DoEvents();
            if(zone.Covers.Any(c=>c.Up)||GetForegroundWindow()!=foreground)throw new Exception(zone.Key+": uncover or focus check failed");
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
                // Written down, but no reason to end: every cover would go.
                Application.ThreadException+=(s,e)=>{try{File.WriteAllText(Path.ChangeExtension(PrivacyKeys.StatusPath,"log"),e.Exception.ToString());}catch(Exception){}};
                using(var keys=new PrivacyKeys()){
                    if(args.Contains("--self-test")){keys.SelfTest();return;}
                    Application.Run();
                }
            }catch(Exception ex){File.WriteAllText(Path.ChangeExtension(PrivacyKeys.StatusPath,"log"),ex.ToString());Environment.ExitCode=1;}
        }
    }
}
