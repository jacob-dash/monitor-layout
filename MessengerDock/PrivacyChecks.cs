using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

// Checks for the black-out covers' order (check-privacy.ps1). The windows are real but open on a Windows
// desktop of their own that is never shown, so nothing on the screens is touched and no focus is taken. No key is
// registered and no status file is written.
internal static class PrivacyChecks {
    delegate IntPtr Subclass(IntPtr h, uint message, IntPtr w, IntPtr l, UIntPtr id, IntPtr data);
    [DllImport("comctl32.dll")] static extern bool SetWindowSubclass(IntPtr h, Subclass callback, UIntPtr id, IntPtr data);
    [DllImport("comctl32.dll")] static extern IntPtr DefSubclassProc(IntPtr h, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] static extern IntPtr GetActiveWindow();
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateDesktop(string name, IntPtr device, IntPtr mode, uint flags, uint access, IntPtr security);
    [DllImport("user32.dll")] static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("user32.dll",SetLastError=true)] static extern bool SetThreadDesktop(IntPtr desktop);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);

    static void Check(bool ok, string what) {if(!ok)throw new Exception("FAILED: "+what);Console.WriteLine("ok  "+what);}
    static Seen At(int handle, int x, int y, int width, int height) {return new Seen {Handle=new IntPtr(handle),Area=new Rectangle(x,y,width,height)};}

    static void Rules() {
        var all=At(1,0,0,100,100); var dock=At(2,10,10,20,20);
        var covers=new[]{all,dock}; var ours=new[]{all.Handle,dock.Handle,new IntPtr(3)};
        Func<Seen[],bool> settled=desktop=>CoverStack.Settled(covers,ours,desktop);
        Check(settled(new[]{all,dock,At(9,0,0,100,100)}),"in order, with the app underneath: left alone");
        Check(!settled(new[]{dock,all}),"the small cover in front of the big one: out of order");
        Check(!settled(new[]{At(9,90,90,50,50),all,dock}),"a window over the big cover");
        Check(!settled(new[]{all,At(9,15,15,5,5),dock}),"a window between the covers, over the small one");
        Check(settled(new[]{all,At(9,50,50,5,5),dock}),"a window under the big cover and beside the small one");
        Check(settled(new[]{At(9,200,0,50,50),all,dock}),"a window in front, but on another screen");
        Check(settled(new[]{At(3,0,0,100,100),all,dock}),"a cover about to be lifted is no stranger");
        Check(!settled(new[]{all}),"a missing cover");
        Check(!settled(new[]{all,At(2,10,10,20,19)}),"a cover that is not where its window is");
    }

    static readonly List<Zone> zones=new List<Zone>();
    static readonly List<string> wrong=new List<string>();
    static int moves;
    static Subclass watcher=Watch;
    // Called by Windows each time a cover was moved in the order, shown or hidden: looks at what is on the desktop then.
    static IntPtr Watch(IntPtr h, uint message, IntPtr w, IntPtr l, UIntPtr id, IntPtr data) {
        var result=DefSubclassProc(h,message,w,l);
        if(message==0x0047) {moves++;Look();}  // WM_WINDOWPOSCHANGED
        return result;
    }
    static Func<string> look=()=>null;
    static void Look() {var bad=look();if(bad!=null)wrong.Add(bad);}

    // What the window itself draws, asked of it alone: the screen is not read.
    static bool PaintsBlack(PrivacyCover cover) {
        using(var picture=new Bitmap(cover.Width,cover.Height)) {
            using(var canvas=Graphics.FromImage(picture)) canvas.Clear(Color.Magenta);
            cover.DrawToBitmap(picture,new Rectangle(Point.Empty,cover.Size));
            int lit=0;
            for(int x=0;x<picture.Width;x++)for(int y=0;y<picture.Height;y++) {
                var c=picture.GetPixel(x,y);
                if(c.R>90||c.G>90||c.B>90)return false;
                if(c.R>40)lit++;
            }
            return lit>0;
        }
    }

    static int Depth(List<Seen> desktop, IntPtr h) {return desktop.FindIndex(w=>w.Handle==h);}

    static void Windows() {
        int x=SystemInformation.VirtualScreen.Right+3000, y=SystemInformation.VirtualScreen.Bottom+3000;
        var screen=new Rectangle(x,y,900,600); var panel=new Rectangle(x+100,y+100,300,200); var tile=new Rectangle(x+350,y+150,300,200);
        var dockAt=panel;
        zones.Add(new Zone {Key="Hide dock",Name="dock",Targets=()=>new[]{dockAt}});
        zones.Add(new Zone {Key="Hide wall",Name="wall",Targets=()=>new[]{tile}});
        zones.Add(new Zone {Key="Hide all",Name="all",Targets=()=>new[]{screen}});
        Zone dock=zones[0], wall=zones[1], all=zones[2];
        foreach(var zone in zones) {
            var cover=new PrivacyCover(zone.Key); zone.Covers.Add(cover);
            SetWindowSubclass(cover.Handle,watcher,UIntPtr.Zero,IntPtr.Zero);
        }
        var stack=new CoverStack(zones);
        Action<int> ticks=count=>{for(int i=0;i<count;i++){stack.Arrange();Application.DoEvents();}};
        Func<Zone,IntPtr> handle=zone=>zone.Covers[0].Handle;
        // The dock's app: topmost like the walls, and it must have a cover over it at every moment once it is hidden.
        using(var app=new PrivacyCover("test app")) {
            app.Place(panel,new IntPtr(-1));
            look=()=>{
                var desktop=CoverStack.Desktop(); int under=Depth(desktop,app.Handle);
                bool hidden=zones.Any(z=>{int at=Depth(desktop,handle(z));return at>=0&&at<under&&desktop[at].Area.Contains(panel);});
                if(!hidden) return "the app showed";
                var order=zones.AsEnumerable().Reverse().Select(z=>Depth(desktop,handle(z))).Where(at=>at>=0).ToList();
                return order.SequenceEqual(order.OrderBy(at=>at))?null:"covers changed places";
            };
            dock.On=true;ticks(1);
            Check(dock.Covers[0].Up&&dock.Covers[0].Bounds==panel,"one cover goes over its window");
            Check(PaintsBlack(dock.Covers[0]),"and paints itself black, with its one line");
            wall.On=true;all.On=true;ticks(1);
            Check(zones.All(z=>z.Covers[0].Up),"three covers are up, one inside another and two half over each other");
            int moved=moves,placed=stack.Placings;
            ticks(200);
            Check(moves==moved&&stack.Placings==placed,"200 looks with nothing changed touch no window");
            Check(wrong.Count==0,"and the covers never changed places while they came up");

            // The way it was before CoverStack: each zone brings its own cover to the front, at every look.
            foreach(var zone in zones) zone.Covers[0].Place(zone.Targets()[0],new IntPtr(-1));
            Check(wrong.Contains("covers changed places"),"(the check sees the old flicker)");
            ticks(1);wrong.Clear();placed=stack.Placings;

            SetWindowPos(app.Handle,new IntPtr(-1),0,0,0,0,0x0013);  // the app comes to the front, as the walls do
            Look();Check(wrong.Count==1,"(the check sees an app that comes out in front)");wrong.Clear();
            ticks(1);Look();
            Check(stack.Placings==placed+1&&wrong.Count==0,"an app that comes to the front is covered again at the next look");

            all.On=false;ticks(1);Look();
            Check(!all.Covers[0].Up&&dock.Covers[0].Up&&wrong.Count==0,"lifting the big cover leaves the small one up");
            all.On=true;ticks(1);
            SetWindowPos(app.Handle,handle(all),0,0,0,0,0x0013);  // between the covers, seen by nobody
            all.On=false;ticks(1);Look();
            Check(!all.Covers[0].Up&&wrong.All(w=>w!="the app showed"),"lifting the big cover first covers what had slipped under it");
            wrong.Clear();

            dock.On=false;all.On=true;stack.Arrange();dock.On=true;ticks(1);Look();
            Check(dock.Covers[0].Up&&wrong.Count==0,"a cover switched on under the big one comes up under it, not in front");
            dockAt=new Rectangle(x+120,y+90,320,240);ticks(1);
            Check(dock.Covers[0].Bounds==dockAt&&wrong.Count==0,"a cover follows its window without coming to the front");
            dockAt=panel;ticks(1);
            for(int i=0;i<20;i++){all.On=!all.On;stack.Arrange();wall.On=!wall.On;stack.Arrange();}
            ticks(1);Look();
            Check(!wrong.Contains("the app showed"),"switching the others on and off quickly never shows the app");
            Check(GetActiveWindow()==IntPtr.Zero,"no cover takes the focus");
            dock.On=all.On=true;ticks(1);
            var where=dock.Targets; dock.Targets=()=>{throw new InvalidOperationException();}; all.On=false;stack.Arrange();
            Look();Check(all.Covers[0].Up&&PrivacyKeys.State(all)=="covered"&&!wrong.Contains("the app showed"),"an error lifts nothing, and the state says so");
            dock.Targets=where;ticks(1);
            Check(!all.Covers[0].Up&&PrivacyKeys.State(dock)=="covered"&&PrivacyKeys.State(all)!="covered","after it the big cover is lifted");
            all.On=false;wall.On=false;dock.On=false;ticks(1);wrong.Clear();  // all lifted: the app does show
            dock.Targets=()=>{throw new InvalidOperationException();}; dock.On=true;all.On=true;ticks(1);Look();
            Check(all.Covers[0].Up&&!wrong.Contains("the app showed"),"a zone in trouble does not keep Hide all from covering");
            dock.Registered=true;
            Check(PrivacyKeys.State(dock)=="on, but could not be covered","and its state says it could not be covered");
            dock.Targets=where;ticks(1);wrong.Clear();
            SendMessage(handle(all),0x0010,IntPtr.Zero,IntPtr.Zero);Application.DoEvents();Look();
            Check(all.Covers[0].Up&&wrong.Count==0,"a cover asked to close by another program stays");
            var watching=look;look=()=>null;
            all.Covers[0].Dispose();wall.Covers[0].Dispose();ticks(1);look=watching;Look();
            Check(all.Covers[0].Up&&stack.Refused==null&&wrong.Count==0,"a destroyed cover is replaced, and one of a zone that is off harms nothing");
            dock.On=wall.On=all.On=false;ticks(1);
            Check(zones.All(z=>!z.Covers[0].Up),"all lifted");
        }
    }

    [STAThread] static int Main(string[] args) {
        try {
            SetProcessDpiAwarenessContext(new IntPtr(-4));
            Rules();
            if(args.Contains("--no-windows")){Console.WriteLine("Rules passed; the checks with windows were left out.");return 0;}
            Exception failed=null; IntPtr desktop=IntPtr.Zero;
            var thread=new Thread(()=>{
                try {
                    desktop=CreateDesktop("PepsiPrivacyChecks"+Process.GetCurrentProcess().Id,IntPtr.Zero,IntPtr.Zero,0,0x10000000,IntPtr.Zero);  // GENERIC_ALL
                    // Without it there is no check: never on the desktop somebody is working at.
                    if(desktop==IntPtr.Zero||!SetThreadDesktop(desktop))throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                    Windows();
                } catch(Exception ex) {failed=ex;}
                finally {look=()=>null;foreach(var cover in zones.SelectMany(z=>z.Covers))cover.Dispose();}
            });
            thread.SetApartmentState(ApartmentState.STA);thread.Start();thread.Join();
            if(desktop!=IntPtr.Zero)CloseDesktop(desktop);
            if(failed!=null)throw failed;
            Console.WriteLine("Monitor Privacy checks passed.");return 0;
        } catch(Exception ex) {
            Console.WriteLine(ex.Message);foreach(var bad in wrong.Distinct())Console.WriteLine("  seen: "+bad);
            return 1;
        }
    }
}
