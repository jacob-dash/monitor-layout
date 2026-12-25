using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Automation;
using System.Windows.Forms;
using System.Xml.Serialization;

namespace MessengerDock {
    public static class Native {
        public delegate bool EnumProc(IntPtr hwnd, IntPtr data);
        [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
        [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
        [StructLayout(LayoutKind.Sequential)] public struct Placement {
            public int Length, Flags, ShowCmd; public Point Min, Max; public Rect Normal;
        }
        [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc callback, IntPtr data);
        [DllImport("user32.dll")] public static extern IntPtr GetDC(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr hwnd, IntPtr dc);
        [DllImport("gdi32.dll")] public static extern uint GetPixel(IntPtr dc, int x, int y);
        [DllImport("user32.dll")] public static extern bool SetLayeredWindowAttributes(IntPtr hwnd, uint key, byte alpha, uint flags);
        [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern IntPtr GetParent(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr hwnd, uint flags);
        [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
        [DllImport("user32.dll", EntryPoint="GetWindowLongPtrW")] public static extern IntPtr GetStyle(IntPtr hwnd, int index);
        [DllImport("user32.dll", EntryPoint="SetWindowLongPtrW", SetLastError=true)] public static extern IntPtr SetStyle(IntPtr hwnd, int index, IntPtr value);
        [DllImport("user32.dll", SetLastError=true)] public static extern IntPtr SetParent(IntPtr child, IntPtr parent);
        [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd, int cmd);
        [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int width, int height, uint flags);
        [DllImport("user32.dll")] public static extern bool GetWindowPlacement(IntPtr hwnd, ref Placement placement);
        [DllImport("user32.dll")] public static extern bool SetWindowPlacement(IntPtr hwnd, ref Placement placement);
        [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern IntPtr SetFocus(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern IntPtr SetActiveWindow(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern IntPtr GetFocus();
        [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint from,uint to,bool attach);
        [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
        public delegate IntPtr KeyboardProc(int code,IntPtr message,IntPtr data);
        [DllImport("user32.dll",SetLastError=true)] public static extern IntPtr SetWindowsHookEx(int type,KeyboardProc callback,IntPtr module,uint thread);
        [DllImport("user32.dll")] public static extern bool UnhookWindowsHookEx(IntPtr hook);
        [DllImport("user32.dll")] public static extern IntPtr CallNextHookEx(IntPtr hook,int code,IntPtr message,IntPtr data);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] public static extern IntPtr GetModuleHandle(string module);
        [DllImport("user32.dll")] public static extern bool ReleaseCapture();
        [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hwnd,uint msg,IntPtr wp,IntPtr lp);
        [DllImport("user32.dll")] public static extern IntPtr BeginDeferWindowPos(int count);
        [DllImport("user32.dll")] public static extern IntPtr DeferWindowPos(IntPtr batch,IntPtr hwnd,IntPtr after,int x,int y,int width,int height,uint flags);
        [DllImport("user32.dll")] public static extern bool EndDeferWindowPos(IntPtr batch);
        [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr hwnd, uint message, IntPtr wp, IntPtr lp);
        [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern uint GetDpiForSystem();
        [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
        [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent,IntPtr after,string className,string title);
        [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr hwnd,out Rect rect);
        [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr hwnd,ref Point point);
        [DllImport("gdi32.dll")] public static extern IntPtr CreateRectRgn(int left,int top,int right,int bottom);
        [DllImport("gdi32.dll")] public static extern bool DeleteObject(IntPtr handle);
        [DllImport("user32.dll")] public static extern int GetWindowRgn(IntPtr hwnd,IntPtr region);
        [DllImport("gdi32.dll")] public static extern uint GetRegionData(IntPtr region,uint size,byte[] data);
        [DllImport("gdi32.dll")] public static extern IntPtr ExtCreateRegion(IntPtr transform,uint size,byte[] data);
        [DllImport("user32.dll")] public static extern int SetWindowRgn(IntPtr hwnd,IntPtr region,bool redraw);
        [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
        [DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);
        [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr hwnd, int attribute, out int value, int size);
        [DllImport("shell32.dll", CharSet=CharSet.Unicode)] public static extern int SetCurrentProcessExplicitAppUserModelID(string id);
        [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd,System.Text.StringBuilder name,int maximum);
        public static string ClassName(IntPtr hwnd) { var name=new System.Text.StringBuilder(128); return GetClassName(hwnd,name,name.Capacity)>0?name.ToString():""; }
        // For another process's window this reads the stored caption without sending it a message, so a hung app cannot stall the dock.
        [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd,System.Text.StringBuilder text,int maximum);
        public static string Title(IntPtr hwnd) { var text=new System.Text.StringBuilder(256); return GetWindowText(hwnd,text,text.Capacity)>0?text.ToString():""; }
        [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] static extern bool QueryFullProcessImageName(IntPtr process, int flags, System.Text.StringBuilder name, ref int size);
        // Find and Matches ask this for every top-level window on every 750 ms poll. Process.MainModule walked
        // the whole module list (and threw for protected processes) each time: while a tab waited for an app
        // that was restarting itself (Telegram after an update), the dock's UI thread sat at 100 % for the
        // 35 s attach window and Windows closed it as hung. QueryFullProcessImageName is one cheap call.
        public static string Exe(IntPtr hwnd) {
            int pid; GetWindowThreadProcessId(hwnd, out pid);
            return ProcessExe(pid);
        }
        public static string ProcessExe(int pid) {
            if(pid<=0) return "";
            var process=OpenProcess(0x1000,false,pid); // PROCESS_QUERY_LIMITED_INFORMATION
            if(process==IntPtr.Zero) return "";
            try { var name=new System.Text.StringBuilder(1024); int size=name.Capacity; return QueryFullProcessImageName(process,0,name,ref size)?name.ToString(0,size):""; }
            finally { CloseHandle(process); }
        }
        // The path the process was started from, which survives a rename of the running exe (unlike Exe).
        // Only the dock's own instance checks use it: the exe swap renames the running dock first, and the
        // new build must still find and --close it. Slow; call it last in a filter.
        public static string LaunchedExe(IntPtr hwnd) {
            int pid; GetWindowThreadProcessId(hwnd, out pid);
            try { using (var p = Process.GetProcessById(pid)) return p.MainModule.FileName; } catch { return ""; }
        }
    }

    public class SavedClient {
        public string Name, Executable;
        public long Handle, Style, ExStyle, Owner;
        public int ProcessId;
        public bool WasHidden;
        public bool WasCloaked;
        public int OriginalNcPolicy,OriginalCornerPreference,OriginalBorderColor=-1;
        static int FrameValue(IntPtr h,int attribute,int fallback) {
            int value; return Native.DwmGetWindowAttribute(h,attribute,out value,4)==0?value:fallback;
        }
        public void CaptureFrame() {
            var h=new IntPtr(Handle);
            OriginalNcPolicy=FrameValue(h,2,0); OriginalCornerPreference=FrameValue(h,33,0); OriginalBorderColor=FrameValue(h,34,-1);
        }
        // shadow=false turns DWM non-client rendering off instead of forcing it on: the window then casts no
        // drop shadow onto the panel below the dock (T3 Code's darkened NewsMap's top rows while it was focused).
        public void HideFrame(bool shadow=true) {
            var h=new IntPtr(Handle); int composited=shadow?2:1,noBorder=-2,square=1;
            Native.DwmSetWindowAttribute(h,2,ref composited,4);
            Native.DwmSetWindowAttribute(h,34,ref noBorder,4);
            Native.DwmSetWindowAttribute(h,33,ref square,4);
        }
        public void RestoreFrame() {
            var h=new IntPtr(Handle);
            Native.DwmSetWindowAttribute(h,2,ref OriginalNcPolicy,4);
            Native.DwmSetWindowAttribute(h,34,ref OriginalBorderColor,4);
            Native.DwmSetWindowAttribute(h,33,ref OriginalCornerPreference,4);
        }
        [XmlIgnore] public int DockLeft,DockTop,DockRight,DockBottom;
        [XmlIgnore] public int NativeTitleDip=48,TitleAttempts;
        [XmlIgnore] public bool MeasuringTitle;
        public byte[] Region;
        public Native.Placement Placement;
        public bool Matches() {
            var h = new IntPtr(Handle); int pid;
            Native.GetWindowThreadProcessId(h, out pid);
            return Native.IsWindow(h) && pid == ProcessId && String.Equals(Native.Exe(h), Executable, StringComparison.OrdinalIgnoreCase);
        }
        public bool IsHostedByRunningDock() {
            if(!Matches())return false;
            var h=new IntPtr(Handle);
            var holder=(Native.GetStyle(h,-16).ToInt64()&0x40000000L)!=0?Native.GetParent(h):Native.GetStyle(h,-8);
            return holder!=IntPtr.Zero && Native.IsWindow(holder) && String.Equals(Native.LaunchedExe(holder),Application.ExecutablePath,StringComparison.OrdinalIgnoreCase);
        }
        public void Restore(bool show=true) {
            if (!Matches()) return;
            var h = new IntPtr(Handle);
            Native.ShowWindow(h, 0);
            if((Native.GetStyle(h,-16).ToInt64()&0x40000000L)!=0) Native.SetParent(h,IntPtr.Zero);
            Native.SetStyle(h, -8, new IntPtr(Owner));
            Native.SetStyle(h, -16, new IntPtr(Style));
            Native.SetStyle(h, -20, new IntPtr(ExStyle));
            RestoreFrame();
            IntPtr region=Region!=null && Region.Length>0 ? Native.ExtCreateRegion(IntPtr.Zero,(uint)Region.Length,Region) : IntPtr.Zero;
            if(Native.SetWindowRgn(h,region,true)==0 && region!=IntPtr.Zero) Native.DeleteObject(region);
            Native.SetWindowPos(h, IntPtr.Zero, 0, 0, 0, 0, 0x0037);
            var placement = Placement; placement.Length = Marshal.SizeOf(typeof(Native.Placement));
            if(!show) placement.ShowCmd=0;
            Native.SetWindowPlacement(h, ref placement);
            int cloak=WasCloaked?1:0; Native.DwmSetWindowAttribute(h,13,ref cloak,4);
            // Original minimized clients stay minimized after the container closes.
            Native.ShowWindow(h, !show || WasHidden ? 0 : Placement.ShowCmd == 2 ? 2 : Placement.ShowCmd == 3 ? 3 : 1);
        }
    }
    public class DiscordProfile {
        public string Name="", Executable="Discord.exe", Folder="", Updater="";
        public bool Closed,PasswordManager,Mail,Notes,BlueDial,Removed,Pinned,Phoenix,T3,Donut;
        public string Web; // id of a spherein.space panel shown as a web page (WebSites.cs)
        // Read only to move tabs saved by the Serein-based dock over to Phoenix; always saved as false.
        public bool Serein;
        public bool LaunchAtStartup=true,StartupConfigured;
        public string Accent="";
        public int TitleBarHeightDip, ContentTitleBarHeightDip;
        public string InstanceId;
        public string DataFolder=""; // Phoenix account: its own LIBDISCORD_DATA_DIR
        public int InstanceProcessId;
        public long InstanceProcessStartUtcTicks;
    }
    public class Preferences {
        public int X=180, Y=140, Width=1800, Height=1300, Selected, ActiveDiscord;
        public bool Maximized,TelegramClosed; public bool DiscordTitleBar, TelegramTitleBar;
        public List<DiscordProfile> DiscordProfiles=new List<DiscordProfile>();
        public List<int> TabOrder=new List<int>();
        public bool PasswordsEnabled=true,MailEnabled=true,NotesEnabled=true,BlueDialEnabled=true,T3Enabled=true,WebTabsEnabled=true,DonutEnabled=true;
        // NewsMap listens on its own port and only answers its public host name.
        public string NotesUrl="http://127.0.0.1:3001", NotesHost="localhost:3000";
        public bool CloseToTray,MinimizeToTray,StartWithWindows,HideTaskbarButton;
        public VaultOptions Vault=new VaultOptions();
    }
    public static class Storage {
        public static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MessengerDock");
        public static string FilePath(string name) { Directory.CreateDirectory(Folder); return Path.Combine(Folder, name); }
        public static void Save<T>(string name, T value) {
            var path=FilePath(name); var temp=path+".tmp";
            using(var s=File.Create(temp)) new XmlSerializer(typeof(T)).Serialize(s,value);
            if(File.Exists(path)) File.Delete(path); File.Move(temp,path);
        }
        public static T Read<T>(string name) where T:new() {
            try { using(var s=File.OpenRead(FilePath(name))) return (T)new XmlSerializer(typeof(T)).Deserialize(s); }
            catch { return new T(); }
        }
        public static void Log(Exception e) { try { File.AppendAllText(FilePath("error.log"), DateTime.Now+" "+e+Environment.NewLine); } catch {} }
    }
    public static class Chrome {
        public static Color Color(string value) { return ColorTranslator.FromHtml(value); }
        public static GraphicsPath Round(RectangleF r,float radius) {
            var path=new GraphicsPath(); float d=radius*2;
            path.AddArc(r.X,r.Y,d,d,180,90); path.AddArc(r.Right-d,r.Y,d,d,270,90);
            path.AddArc(r.Right-d,r.Bottom-d,d,d,0,90); path.AddArc(r.X,r.Bottom-d,d,d,90,90); path.CloseFigure(); return path;
        }
        public static void AppIcon(Graphics g,RectangleF bounds,bool telegram,Color color) {
            var state=g.Save(); g.TranslateTransform(bounds.X,bounds.Y); g.ScaleTransform(bounds.Width/24,bounds.Height/24);
            using(var brush=new SolidBrush(color)) {
                if(telegram) {
                    g.FillPolygon(brush,new[]{new PointF(2,10),new PointF(22,2),new PointF(18,22),new PointF(11,16),new PointF(7,20),new PointF(7,13)});
                    using(var pen=new Pen(ColorTranslator.FromHtml("#22211e"),1.2f)) g.DrawLine(pen,7,13,18,6);
                } else {
                    using(var path=new GraphicsPath()) {
                        path.AddBezier(5,5,8,3,16,3,19,5); path.AddBezier(19,5,22,9,23,15,21,18);
                        path.AddLine(21,18,16,20); path.AddLine(16,20,14,17); path.AddLine(14,17,10,17);
                        path.AddLine(10,17,8,20); path.AddLine(8,20,3,18); path.AddBezier(3,18,1,15,2,9,5,5); path.CloseFigure(); g.FillPath(brush,path);
                    }
                    using(var eyes=new SolidBrush(ColorTranslator.FromHtml("#22211e"))) { g.FillEllipse(eyes,6.4f,10,3.2f,4); g.FillEllipse(eyes,14.4f,10,3.2f,4); }
                }
            }
            g.Restore(state);
        }
    }
    public class MenuRenderer : ToolStripProfessionalRenderer {
        public MenuRenderer() { RoundedEdges=false; }
        protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e) {
            e.Graphics.Clear(e.ToolStrip.BackColor);
        }
        protected override void OnRenderImageMargin(ToolStripRenderEventArgs e) {}
        protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e) {
            e.Graphics.SmoothingMode=SmoothingMode.AntiAlias;
            float scale=e.ToolStrip.DeviceDpi/96f;
            using(var path=Chrome.Round(new RectangleF(.5f,.5f,e.ToolStrip.Width-1,e.ToolStrip.Height-1),7*scale))
            using(var pen=new Pen(Chrome.Color("#33312d"))) e.Graphics.DrawPath(pen,path);
        }
        protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) {
            if(!e.Item.Selected || !e.Item.Enabled) return;
            float scale=e.ToolStrip.DeviceDpi/96f;
            e.Graphics.SmoothingMode=SmoothingMode.AntiAlias;
            using(var path=Chrome.Round(new RectangleF(2,1,e.Item.Width-4,e.Item.Height-2),5*scale))
            using(var brush=new SolidBrush(Chrome.Color(e.Item.Name=="closeTab"?"#4a292f":"#2a2926"))) e.Graphics.FillPath(brush,path);
        }
        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e) {
            e.TextColor=Chrome.Color(!e.Item.Enabled?"#8a847a":e.Item.Name=="closeTab"?"#e06c6c":"#ece8e1");
            base.OnRenderItemText(e);
        }
        protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e) {
            using(var pen=new Pen(Chrome.Color("#2a2926"))) e.Graphics.DrawLine(pen,8,e.Item.Height/2,e.Item.Width-8,e.Item.Height/2);
        }
        protected override void OnRenderArrow(ToolStripArrowRenderEventArgs e) {
            var r=e.ArrowRectangle; float x=r.Left+r.Width/2f,y=r.Top+r.Height/2f,s=e.Item.Owner.DeviceDpi/96f;
            e.Graphics.SmoothingMode=SmoothingMode.AntiAlias;
            using(var pen=new Pen(Chrome.Color(e.Item.Enabled?"#b8b2a8":"#8a847a"),1.3f*s))
                e.Graphics.DrawLines(pen,new[]{new PointF(x-2*s,y-3*s),new PointF(x+1*s,y),new PointF(x-2*s,y+3*s)});
        }
    }
    public class ModernMenu : ContextMenuStrip {
        public ModernMenu() {
            Renderer=new MenuRenderer(); BackColor=Chrome.Color("#22211e"); ForeColor=Chrome.Color("#ece8e1");
            Font=new Font("Segoe UI Variable Text",9.5f); ShowImageMargin=false; ShowCheckMargin=false;
            Padding=new Padding(8); DropShadowEnabled=true;
        }
        void StylePopup(ToolStripDropDown popup) {
            float scale=DeviceDpi/96f;
            popup.Renderer=Renderer; popup.BackColor=BackColor; popup.ForeColor=ForeColor; popup.Font=Font;
            popup.Padding=new Padding((int)Math.Round(7*scale));
            var dropdown=popup as ToolStripDropDownMenu;
            if(dropdown!=null) { dropdown.ShowImageMargin=false; dropdown.ShowCheckMargin=false; }
            foreach(ToolStripItem item in popup.Items) {
                item.Padding=item is ToolStripSeparator?new Padding(0,3,0,3):new Padding((int)Math.Round(10*scale),(int)Math.Round(6*scale),(int)Math.Round(10*scale),(int)Math.Round(6*scale));
                var parent=item as ToolStripMenuItem;
                if(parent!=null && parent.HasDropDownItems) StylePopup(parent.DropDown);
            }
        }
        protected override void OnOpening(System.ComponentModel.CancelEventArgs e) { StylePopup(this); base.OnOpening(e); }
        protected override void OnSizeChanged(EventArgs e) {
            base.OnSizeChanged(e);
            if(Width<16 || Height<16) return;
            using(var path=Chrome.Round(new RectangleF(0,0,Width,Height),7*DeviceDpi/96f)) {
                var old=Region; Region=new Region(path); if(old!=null) old.Dispose();
            }
        }
    }
    public class TabButton : Button {
        public bool Selected, Reordering;
        public int DragAnchorX { get; private set; }
        public Color Accent=Color.Empty; public bool Pinned;
        // Icon only: the name is in the tooltip. LayoutChrome sets it on the last tabs when the names do not all fit.
        public bool Compact;
        public Color ActiveSurface=Chrome.Color("#2a2926"), HoverSurface=Chrome.Color("#22211e"), ActiveText=Chrome.Color("#ece8e1"), InactiveText=Chrome.Color("#b8b2a8");
        bool hover,down,closePressed,dragging,suppressClick;
        Point dragOrigin;
        public event MouseEventHandler ReorderMoved;
        public event EventHandler ReorderFinished;
        void FinishReorder() {
            if(!dragging) return;
            dragging=false; down=false; Cursor=Cursors.Hand; Invalidate();
            var handler=ReorderFinished; if(handler!=null) handler(this,EventArgs.Empty);
        }
        public event EventHandler CloseRequested;
        readonly bool telegram,vault;
        public bool Mail,Notes,BlueDial,T3,Donut;
        public WebSite Web;
        public TabButton(string name,bool isTelegram,bool isVault=false) {
            Text=name; telegram=isTelegram; vault=isVault; FlatStyle=FlatStyle.Flat; FlatAppearance.BorderSize=0;
            BackColor=Chrome.Color("#1b1a18"); ForeColor=Chrome.Color("#b8b2a8");
            Font=new Font("Segoe UI Variable Text",9.5f,FontStyle.Regular); Cursor=Cursors.Hand; TabStop=true;
            AccessibleName=name; AccessibleRole=AccessibleRole.PageTab;
            // Treat tabs like a browser's nonactivating title-bar controls.
            // A mouse gesture must not move focus out of a native editor.
            SetStyle(ControlStyles.Selectable,false); TabStop=false;
            SetStyle(ControlStyles.OptimizedDoubleBuffer|ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint,true);
        }
        protected override void WndProc(ref Message m) {
            // MA_NOACTIVATE delivers the mouse gesture while leaving keyboard
            // activation with the native client, including its renderer child.
            if(m.Msg==0x0021) { m.Result=new IntPtr(3); return; }
            base.WndProc(ref m);
        }
        protected override void OnMouseEnter(EventArgs e) { hover=true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover=false; down=false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { suppressClick=false; DragAnchorX=e.X; dragOrigin=PointToScreen(e.Location); closePressed=e.Button==MouseButtons.Left && !T3 && !Compact && e.X>=Width-(int)(24*Height/26f); down=true; Invalidate(); base.OnMouseDown(e); }
        protected override void OnMouseMove(MouseEventArgs e) {
            base.OnMouseMove(e);
            if(e.Button!=MouseButtons.Left || closePressed || !Capture) return;
            var point=PointToScreen(e.Location); var size=SystemInformation.DragSize;
            if(!dragging && new Rectangle(dragOrigin.X-size.Width/2,dragOrigin.Y-size.Height/2,size.Width,size.Height).Contains(point)) return;
            dragging=true; suppressClick=true; Cursor=Cursors.SizeWE;
            var handler=ReorderMoved; if(handler!=null) handler(this,e);
        }
        protected override void OnMouseCaptureChanged(EventArgs e) { base.OnMouseCaptureChanged(e); if(!Capture) FinishReorder(); }
        protected override void OnMouseUp(MouseEventArgs e) { down=false; Invalidate(); base.OnMouseUp(e); FinishReorder(); }
        protected override void OnClick(EventArgs e) {
            if(suppressClick) return;
            if(closePressed) { closePressed=false; var handler=CloseRequested; if(handler!=null) handler(this,EventArgs.Empty); }
            else base.OnClick(e);
        }
        protected override void OnPaint(PaintEventArgs e) {
            var g=e.Graphics; g.SmoothingMode=SmoothingMode.AntiAlias;
            g.Clear(BackColor); float s=Height/26f;
            if(Selected||hover||Reordering) using(var p=Chrome.Round(new RectangleF(1,1,Width-2,Height-2),7*s)) {
                using(var b=new SolidBrush(Reordering?ControlPaint.Light(ActiveSurface,.12f):down?HoverSurface:Selected?ActiveSurface:HoverSurface)) g.FillPath(b,p);
            }
            if(Reordering) using(var outline=Chrome.Round(new RectangleF(1,1,Width-2,Height-2),7*s))
                using(var pen=new Pen(Color.FromArgb(100,InactiveText),s)) g.DrawPath(pen,outline);
            var iconState=g.Save(); if(Compact) g.TranslateTransform((Width-16*s)/2f-10*s,0);
            if(vault) {
                using(var pen=new Pen(Chrome.Color("#7fbf8f"),1.7f*s)) g.DrawArc(pen,14*s,5*s,8*s,9*s,180,180);
                using(var brush=new SolidBrush(Chrome.Color("#7fbf8f"))) g.FillRectangle(brush,11*s,11*s,14*s,10*s);
                using(var pen=new Pen(BackColor,1.4f*s)) g.DrawLine(pen,18*s,14*s,18*s,18*s);
            } else if(BlueDial) {
                using(var phone=new Font("Segoe MDL2 Assets",15*s,FontStyle.Regular,GraphicsUnit.Pixel))
                    TextRenderer.DrawText(g,"\uE717",phone,new Rectangle((int)(8*s),(int)(4*s),(int)(21*s),(int)(19*s)),Chrome.Color("#7fbf8f"),TextFormatFlags.NoPadding|TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
            } else if(Web!=null) {
                WebSites.DrawTile(g,Web,new RectangleF(10*s,5*s,16*s,16*s),BackColor);
            } else if(T3) {
                using(var brush=new SolidBrush(Chrome.Color("#ece8e1"))) using(var tile=Chrome.Round(new RectangleF(10*s,5*s,16*s,16*s),3*s)) g.FillPath(brush,tile);
                using(var mark=new Font("Segoe UI Variable Text",8.5f*s,FontStyle.Bold,GraphicsUnit.Pixel))
                    TextRenderer.DrawText(g,"T3",mark,new Rectangle((int)(10*s),(int)(5*s),(int)(16*s),(int)(16*s)),BackColor,TextFormatFlags.NoPadding|TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
            } else if(Donut) {
                // A ring in the site accent: the donut.
                using(var pen=new Pen(Chrome.Color("#d97757"),4f*s)) g.DrawEllipse(pen,12.5f*s,7.5f*s,11*s,11*s);
            } else if(Mail) {
                using(var brush=new SolidBrush(Chrome.Color("#d9a657"))) using(var envelope=Chrome.Round(new RectangleF(10*s,7*s,16*s,12*s),2*s)) g.FillPath(brush,envelope);
                using(var pen=new Pen(BackColor,1.4f*s)) g.DrawLines(pen,new[]{new PointF(11*s,8.5f*s),new PointF(18*s,14*s),new PointF(25*s,8.5f*s)});
            } else if(Notes) {
                using(var brush=new SolidBrush(Chrome.Color("#e58b6d"))) using(var page=Chrome.Round(new RectangleF(11.5f*s,5*s,13*s,16*s),2*s)) g.FillPath(brush,page);
                using(var pen=new Pen(BackColor,1.3f*s)) for(int line=0;line<3;line++) g.DrawLine(pen,14.5f*s,(9.5f+line*3.5f)*s,(line==2?19.5f:21.5f)*s,(9.5f+line*3.5f)*s);
            } else Chrome.AppIcon(g,new RectangleF(10*s,5*s,16*s,16*s),telegram,Chrome.Color(telegram?"#56b6e8":"#d97757"));
            if(Compact) { if(!Accent.IsEmpty)using(var accent=new SolidBrush(Accent))g.FillEllipse(accent,22*s,18*s,5*s,5*s); g.Restore(iconState); return; }
            g.Restore(iconState);
            TextRenderer.DrawText(g,Text,Font,new Rectangle((int)(33*s),0,Width-(int)(61*s),Height),Selected?ActiveText:InactiveText,TextFormatFlags.Left|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding|TextFormatFlags.EndEllipsis|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix);
            if(!Accent.IsEmpty)using(var accent=new SolidBrush(Accent))g.FillEllipse(accent,22*s,18*s,5*s,5*s);
            if(Pinned)using(var pin=new Pen(InactiveText,1.2f*s)){g.DrawLine(pin,5*s,7*s,5*s,15*s);g.DrawLine(pin,3*s,9*s,7*s,9*s);}
            float closeX=Width-13*s,closeY=Height/2f;
            if(!T3) using(var pen=new Pen(hover?ActiveText:InactiveText,1.1f*s)) { g.DrawLine(pen,closeX-3*s,closeY-3*s,closeX+3*s,closeY+3*s); g.DrawLine(pen,closeX+3*s,closeY-3*s,closeX-3*s,closeY+3*s); }
            if(Focused && ShowFocusCues) using(var p=Chrome.Round(new RectangleF(3,3,Width-6,Height-6),6*s)) using(var pen=new Pen(Chrome.Color("#8a847a"))) { pen.DashStyle=DashStyle.Dot; g.DrawPath(pen,p); }
        }
    }
    public class ChromeButton : Button {
        readonly string symbol; bool hover;
        public Color HoverSurface=Chrome.Color("#2a2926");
        public bool Maximized;
        public ChromeButton(string name,string kind) {
            AccessibleName=name; symbol=kind; FlatStyle=FlatStyle.Flat; FlatAppearance.BorderSize=0;
            BackColor=Chrome.Color("#1b1a18"); ForeColor=Chrome.Color("#b8b2a8"); TabStop=false;
            SetStyle(ControlStyles.OptimizedDoubleBuffer|ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint,true);
        }
        protected override void OnMouseEnter(EventArgs e) { hover=true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover=false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnPaint(PaintEventArgs e) {
            var g=e.Graphics; g.SmoothingMode=SmoothingMode.AntiAlias; g.Clear(hover?(symbol=="close"?Chrome.Color("#c74549"):HoverSurface):BackColor);
            float s=Height/32f,cx=Width/2f,cy=Height/2f,r=5*s;
            using(var pen=new Pen(hover?Color.White:ForeColor,1.1f*s)) {
                if(symbol=="plus") { g.DrawLine(pen,cx-r,cy,cx+r,cy); g.DrawLine(pen,cx,cy-r,cx,cy+r); }
                else if(symbol=="down") g.DrawLines(pen,new[]{new PointF(cx-r,cy-2*s),new PointF(cx,cy+2*s),new PointF(cx+r,cy-2*s)});
                else if(symbol=="back" || symbol=="forward") { float sign=symbol=="back"?1:-1; g.DrawLines(pen,new[]{new PointF(cx+sign*3*s,cy-r),new PointF(cx-sign*2*s,cy),new PointF(cx+sign*3*s,cy+r)}); }
                else if(symbol=="close") { g.DrawLine(pen,cx-r,cy-r,cx+r,cy+r); g.DrawLine(pen,cx+r,cy-r,cx-r,cy+r); }
                else if(symbol=="min") g.DrawLine(pen,cx-r,cy,cx+r,cy);
                else if(symbol=="max") {
                    if(Maximized) { g.DrawLines(pen,new[]{new PointF(cx-r+3*s,cy-r),new PointF(cx+r,cy-r),new PointF(cx+r,cy+r-3*s)}); g.DrawRectangle(pen,cx-r,cy-r+3*s,7*s,7*s); }
                    else g.DrawRectangle(pen,cx-r,cy-r,2*r,2*r);
                } else using(var b=new SolidBrush(pen.Color)) for(int i=-1;i<=1;i++) g.FillEllipse(b,cx+i*5*s-1.25f*s,cy-1.25f*s,2.5f*s,2.5f*s);
            }
        }
    }
    public class DialogButton : Button {
        bool hovered;
        public bool Primary;
        public DialogButton() { FlatStyle=FlatStyle.Flat; FlatAppearance.BorderSize=0; Cursor=Cursors.Hand; SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer,true); }
        protected override void OnMouseEnter(EventArgs e) { hovered=true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hovered=false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.SmoothingMode=SmoothingMode.AntiAlias; e.Graphics.Clear(BackColor);
            using(var path=Chrome.Round(new RectangleF(0,0,Width-1,Height-1),7*Height/34f))
            using(var brush=new SolidBrush(Chrome.Color(Primary?(hovered?"#e58b6d":"#d97757"):(hovered?"#33312d":"#2a2926")))) e.Graphics.FillPath(brush,path);
            TextRenderer.DrawText(e.Graphics,Text,Font,ClientRectangle,Color.White,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix);
        }
    }
    public class RenameDialog : Form {
        readonly TextBox input=new TextBox();
        public string AccountName { get { return input.Text.Trim(); } }
        public RenameDialog(string name,float scale) {
            Func<int,int> D=value=>(int)Math.Round(value*scale);
            Text="Rename Discord tab"; Font=new Font("Segoe UI Variable Text",10); BackColor=Chrome.Color("#1b1a18"); ForeColor=Chrome.Color("#ece8e1");
            FormBorderStyle=FormBorderStyle.None; StartPosition=FormStartPosition.CenterParent; ShowInTaskbar=false;
            AutoScaleMode=AutoScaleMode.None; ClientSize=new Size(D(410),D(240)); Padding=new Padding(D(24)); DoubleBuffered=true;
            var title=new Label {Text="Rename tab",Font=new Font("Segoe UI Variable Display Semib",16),AutoSize=true,Location=new Point(D(24),D(22))};
            var description=new Label {Text="Give this Discord account a name you recognize.",AutoSize=true,ForeColor=Chrome.Color("#b8b2a8"),Location=new Point(D(24),D(58))};
            var field=new Panel {BackColor=Chrome.Color("#1b1a18"),Bounds=new Rectangle(D(24),D(95),D(362),D(42))};
            field.Paint+=(s,e)=>{ e.Graphics.SmoothingMode=SmoothingMode.AntiAlias; using(var path=Chrome.Round(new RectangleF(0,0,field.Width-1,field.Height-1),D(6))) using(var pen=new Pen(Chrome.Color(input.Focused?"#d97757":"#33312d"),D(1))) e.Graphics.DrawPath(pen,path); };
            input.Text=name; input.MaxLength=60; input.BorderStyle=BorderStyle.None; input.BackColor=field.BackColor; input.ForeColor=ForeColor;
            input.Bounds=new Rectangle(D(12),D(11),D(338),D(24)); field.Controls.Add(input);
            input.GotFocus+=(s,e)=>field.Invalidate(); input.LostFocus+=(s,e)=>field.Invalidate();
            var preview=new Label {Text="",AutoSize=false,ForeColor=Chrome.Color("#8a847a"),Bounds=new Rectangle(D(24),D(145),D(362),D(24)),AutoEllipsis=true};
            Action updatePreview=()=>preview.Text=String.IsNullOrWhiteSpace(input.Text)?"Discord":"Discord - "+input.Text.Trim();
            input.TextChanged+=(s,e)=>updatePreview(); updatePreview();
            var cancel=new DialogButton {Text="Cancel",DialogResult=DialogResult.Cancel,BackColor=BackColor,Bounds=new Rectangle(D(196),D(188),D(88),D(34))};
            var save=new DialogButton {Text="Save name",Primary=true,DialogResult=DialogResult.OK,BackColor=BackColor,Bounds=new Rectangle(D(294),D(188),D(92),D(34))};
            var close=new ChromeButton("Cancel rename","close") {BackColor=BackColor,Bounds=new Rectangle(D(374),D(6),D(30),D(30))};
            close.Click+=(s,e)=>{DialogResult=DialogResult.Cancel; Close();};
            Controls.AddRange(new Control[]{title,description,field,preview,cancel,save,close}); AcceptButton=save; CancelButton=cancel;
            Shown+=(s,e)=>{ int dark=1,corner=2; Native.DwmSetWindowAttribute(Handle,20,ref dark,4); Native.DwmSetWindowAttribute(Handle,33,ref corner,4); input.Focus(); input.SelectAll(); };
        }
        protected override void OnPaint(PaintEventArgs e) { base.OnPaint(e); using(var pen=new Pen(Chrome.Color("#33312d"))) e.Graphics.DrawRectangle(pen,0,0,Width-1,Height-1); }
    }
    public class BufferedPanel : Panel {
        public BufferedPanel() { DoubleBuffered=true; ResizeRedraw=true; }
    }
    public class HeaderWindow : Form {
        public bool Synchronizing;
        public Action<Rectangle> TileRequested;
        [StructLayout(LayoutKind.Sequential)]struct Position {public IntPtr Hwnd,After;public int X,Y,Width,Height,Flags;}
        protected override void WndProc(ref Message m) {
            if(m.Msg==0x0046 && m.LParam!=IntPtr.Zero && !Synchronizing && Visible && TileRequested!=null) {
                var p=(Position)Marshal.PtrToStructure(m.LParam,typeof(Position));
                if((p.Flags&1)==0 && p.Height>Height+8) {
                    var area=new Rectangle((p.Flags&2)==0?p.X:Left,(p.Flags&2)==0?p.Y:Top,p.Width,p.Height);
                    p.Height=Height;Marshal.StructureToPtr(p,m.LParam,false);TileRequested(area);
                }
            }
            base.WndProc(ref m);
        }
        public HeaderWindow() {
            DoubleBuffered=true; Text="Messenger Dock Header"; FormBorderStyle=FormBorderStyle.None;
            ShowInTaskbar=false; StartPosition=FormStartPosition.Manual; AutoScaleMode=AutoScaleMode.None;
        }
        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams {
            get { var p=base.CreateParams; p.ExStyle|=0x08000080; return p; }
        }
    }
    // Electron apps keep an invisible ten-pixel resize border inside their window, and because they draw with
    // DirectComposition that border is painted (in their background grey) even where a window region clips it
    // away. Where the dock's monitor ends, the client window is kept on this monitor instead of hanging over the
    // next one, which brings that strip inside the dock; this cover sits on the strip in the app's own colour.
    // It never takes focus and lets every click through to the app beneath.
    public class EdgeCover : Form {
        // A solid cover also takes the clicks on what it hides (T3 Code's own close button) instead of passing them on.
        readonly bool solid;
        public EdgeCover(bool solid=false) {
            this.solid=solid;
            Text="Messenger Dock Edge"; FormBorderStyle=FormBorderStyle.None; ShowInTaskbar=false;
            StartPosition=FormStartPosition.Manual; AutoScaleMode=AutoScaleMode.None; BackColor=Color.FromArgb(18,18,20);
        }
        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams {
            get { var p=base.CreateParams; p.ExStyle|=0x08000080|0x00080000|(solid?0:0x00000020); return p; } // no-activate, tool, layered, click-through unless solid
        }
        protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); Native.SetLayeredWindowAttributes(Handle,0,255,2); }
        // The bottom cover shows the app's own row of pixels just above it, stretched down, so it continues
        // every column (T3 Code's lighter sidebar and its main area) instead of one flat colour.
        Bitmap row;
        public void ShowRow(Bitmap fresh) { var old=row; row=fresh; if(old!=null) old.Dispose(); Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            if(row==null) { base.OnPaint(e); return; }
            e.Graphics.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
            e.Graphics.PixelOffsetMode=System.Drawing.Drawing2D.PixelOffsetMode.Half;
            e.Graphics.DrawImage(row,new Rectangle(0,0,Width,Height));
        }
        protected override void OnPaintBackground(PaintEventArgs e) { if(row==null) base.OnPaintBackground(e); }
        protected override void Dispose(bool disposing) { if(disposing && row!=null) { row.Dispose(); row=null; } base.Dispose(disposing); }
    }
    public class NativeHeaderLayout {
        public int Height, NavigationWidth, SystemWidth, UtilityWidth;
    }
    // Tracks modifiers and handled shortcut releases only; no text is retained.
    public class TabShortcutState {
        readonly HashSet<uint> modifiers=new HashSet<uint>(), handled=new HashSet<uint>();
        public bool Handle(uint key,bool down,bool active,out int command) {
            command=Int32.MinValue;
            if(key==0x11 || key==0xa2 || key==0xa3 || key==0x10 || key==0xa0 || key==0xa1 || key==0x12 || key==0xa4 || key==0xa5 || key==0x5b || key==0x5c) {
                if(down) modifiers.Add(key); else modifiers.Remove(key); return false;
            }
            if(!down) return handled.Remove(key);
            bool control=modifiers.Contains(0x11)||modifiers.Contains(0xa2)||modifiers.Contains(0xa3);
            bool shift=modifiers.Contains(0x10)||modifiers.Contains(0xa0)||modifiers.Contains(0xa1);
            bool other=modifiers.Any(k=>k==0x12||k==0xa4||k==0xa5||k==0x5b||k==0x5c);
            if(!active || !control || other) return false;
            if(key==9) command=shift?-2:-1;
            else if(!shift && key>=0x31 && key<=0x39) command=(int)key-0x31;
            else return false;
            handled.Add(key); return true;
        }
    }
    public partial class DockForm : Form {
        readonly List<string> names=new List<string>{"Discord","Telegram"};
        readonly List<DiscordProfile> profiles=new List<DiscordProfile>();
        int activeDiscord; bool editingLabel,telegramClosed;
        readonly ContextMenuStrip addMenu=new ModernMenu(), overflowMenu=new ModernMenu();
        readonly ToolStripMenuItem closeTabItem=new ToolStripMenuItem("Close tab") {Name="closeTab"};
        readonly ToolStripMenuItem renameItem=new ToolStripMenuItem("Rename tab");
        readonly ToolStripMenuItem reloadItem=new ToolStripMenuItem("Reload page"), browserItem=new ToolStripMenuItem("Open in browser");
        readonly Panel tabStrip=new BufferedPanel();
        int tabOffset,draggingTab=-1,draggedTabLeft;
        bool settlingTabs;
        readonly Dictionary<int,Rectangle> tabTargets=new Dictionary<int,Rectangle>();
        readonly System.Windows.Forms.Timer tabAnimation=new System.Windows.Forms.Timer {Interval=15};
        readonly List<int> tabOrder=new List<int>();
        readonly List<SavedClient> clients=new List<SavedClient>{null,null};
        readonly List<DateTime> deadlines=new List<DateTime>{DateTime.MinValue,DateTime.MinValue};
        readonly List<TabButton> tabs=new List<TabButton>();
        readonly Panel viewport=new Panel();
        readonly VaultControl vault;
        readonly NotesControl notes;
        readonly Dictionary<int,WebPane> webPanes=new Dictionary<int,WebPane>();
        readonly Label status=new Label();
        readonly Label empty=new Label();
        readonly Panel bar=new BufferedPanel();
        readonly Panel headerSlot=new Panel();
        readonly HeaderWindow header=new HeaderWindow();
        readonly EdgeCover leftEdge=new EdgeCover(), rightEdge=new EdgeCover(), bottomEdge=new EdgeCover(), cornerEdge=new EdgeCover(true);
        Rectangle leftStrip, rightStrip, bottomStrip, cornerStrip; int stripsFor=-1;
        readonly ChromeButton minimize=new ChromeButton("Minimize","min"), maximize=new ChromeButton("Maximize","max"), close=new ChromeButton("Close Messenger Dock","close");
        readonly ChromeButton addClient=new ChromeButton("Add client","plus"), tabOverflow=new ChromeButton("All tabs","down"),
            navigationBack=new ChromeButton("Go back","back"), navigationForward=new ChromeButton("Go forward","forward");
        readonly ContextMenuStrip menu=new ModernMenu();
        readonly ToolTip tips=new ToolTip();
        readonly ToolStripMenuItem connectItem=new ToolStripMenuItem();
        float uiScale=1;
        readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
        readonly Preferences preferences;
        readonly bool persistenceEnabled;
        readonly string recoveryFile=RecoveryFiles.NewSessionName();
        int selected;
        bool closing;
        bool movingWindow,inputResetQueued,activationInputPending;
        protected override CreateParams CreateParams {
            get {
                var p=base.CreateParams;
                // Retain the real Windows move/resize/maximize contract for Aero
                // Snap. Omit WS_CAPTION so Windows cannot add a colored frame
                // around the custom title bar and managed vault surface.
                p.Style=(p.Style&~0x00c00000)|0x000f0000;
                p.ExStyle&=~(0x00000100|0x00000200|0x00020000); // No raised/client/static edge.
                return p;
            }
        }
        public DockForm(Preferences settings=null,string passwordVaultPath=null) {
            Text="Messenger Dock"; Name="MessengerDock";
            BackColor=Chrome.Color("#1b1a18"); ForeColor=Chrome.Color("#ece8e1");
            Font=new Font("Segoe UI Variable Text",10); AutoScaleMode=AutoScaleMode.None; FormBorderStyle=FormBorderStyle.None;
            uiScale=Native.GetDpiForSystem()/96f; Padding=Padding.Empty;
            DoubleBuffered=true; ResizeRedraw=true;
            BackColor=Chrome.Color("#1b1a18");
            MinimumSize=new Size(S(640),S(420)); StartPosition=FormStartPosition.Manual;
            persistenceEnabled=settings==null;
            preferences=settings ?? Storage.Read<Preferences>("preferences.xml");
            telegramClosed=preferences.TelegramClosed;
            Bounds=new Rectangle(preferences.X,preferences.Y,Math.Max(MinimumSize.Width,preferences.Width),Math.Max(MinimumSize.Height,preferences.Height));
            if(!Screen.AllScreens.Any(s=>Rectangle.Intersect(s.WorkingArea,Bounds).Width>150 && Rectangle.Intersect(s.WorkingArea,Bounds).Height>100)) CenterToScreen();
            Bounds=ConstrainToWorkArea(Bounds,Screen.FromRectangle(Bounds).WorkingArea);
            var savedProfiles=(preferences.DiscordProfiles ?? new List<DiscordProfile>()).Select(MigrateSerein).Select(RehomeProfile).ToList();
            var primary=savedProfiles.FirstOrDefault() ?? InstalledPhoenix("");
            profiles.Add(primary); profiles.Add(null);
            foreach(var profile in savedProfiles.Skip(1)) {
                if(profile==null || String.IsNullOrWhiteSpace(profile.Executable) || profiles.Where(p=>p!=null).Any(p=>SameClient(p,profile))) continue;
                if(profile.BlueDial)profile.Name=BlueDialClient.DisplayName;
                profiles.Add(profile); names.Add(profile.Web!=null&&WebSites.Find(profile.Web)!=null?WebSites.Find(profile.Web).Name:profile.PasswordManager?"Passwords":profile.T3?T3Name:profile.Donut?DonutName:profile.Mail?"Mail":profile.Notes?"Notes":profile.BlueDial?BlueDialClient.DisplayName:"Discord"); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            if(preferences.PasswordsEnabled && !profiles.Any(p=>p!=null && p.PasswordManager)) {
                profiles.Add(new DiscordProfile {Name="Passwords",Executable="@passwords",PasswordManager=true});
                names.Add("Passwords"); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            if(preferences.MailEnabled && !profiles.Any(p=>p!=null && p.Mail)) {
                profiles.Add(InstalledMail());
                names.Add("Mail"); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            if(preferences.NotesEnabled && !profiles.Any(p=>p!=null && p.Notes)) {
                profiles.Add(new DiscordProfile {Name="Notes",Executable="@notes",Notes=true});
                names.Add("Notes"); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            if(preferences.BlueDialEnabled && !profiles.Any(p=>p!=null && p.BlueDial)) {
                profiles.Add(new DiscordProfile {Name=BlueDialClient.DisplayName,Executable="@bluedial",BlueDial=true});
                names.Add(BlueDialClient.DisplayName); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            bool t3Added=false;
            if(preferences.T3Enabled && !profiles.Any(p=>p!=null && p.T3)) {
                profiles.Add(InstalledT3());
                names.Add(T3Name); clients.Add(null); deadlines.Add(DateTime.MinValue); t3Added=true;
            }
            if(preferences.DonutEnabled && !profiles.Any(p=>p!=null && p.Donut)) {
                profiles.Add(InstalledDonut());
                names.Add(DonutName); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            if(preferences.WebTabsEnabled) foreach(var site in WebSites.All) if(!profiles.Any(p=>p!=null && p.Web==site.Id)) {
                profiles.Add(new DiscordProfile {Name=site.Name,Executable="@web-"+site.Id,Web=site.Id});
                names.Add(site.Name); clients.Add(null); deadlines.Add(DateTime.MinValue);
            }
            foreach(var p in profiles.Where(p=>p!=null && !p.PasswordManager)){if(!p.LaunchAtStartup)p.Closed=true;else if(p.StartupConfigured)p.Closed=false;}
            tabOrder.AddRange(NormalizeTabOrder(preferences.TabOrder,clients.Count));
            NormalizePinnedOrder();
            activeDiscord=preferences.ActiveDiscord>=0 && preferences.ActiveDiscord<clients.Count && IsDiscordClient(preferences.ActiveDiscord)?preferences.ActiveDiscord:0;
            selected=preferences.Selected>=0 && preferences.Selected<clients.Count?preferences.Selected:0;
            if(t3Added) selected=profiles.FindIndex(p=>p!=null && p.T3); // T3 Code opens in front the first time it joins.
            if(IsClientClosed(selected)) selected=Enumerable.Range(0,clients.Count).FirstOrDefault(i=>!IsClientClosed(i));
            // The app icon is the same orange controller mark the Discord tabs use.
            using(var bitmap=new Bitmap(64,64)) {
                using(var g=Graphics.FromImage(bitmap)) {
                    g.SmoothingMode=SmoothingMode.AntiAlias; g.Clear(Color.Transparent);
                    Chrome.AppIcon(g,new RectangleF(2,3,60,60),false,ColorTranslator.FromHtml("#d97757"));
                }
                var h=bitmap.GetHicon(); Icon=(Icon)Icon.FromHandle(h).Clone(); DestroyIcon(h);
            }
            headerSlot.Dock=DockStyle.Top; headerSlot.Height=S(32);
            bar.Dock=DockStyle.Fill; bar.BackColor=BackColor;
            bar.MouseDown+=DragHeader;
            bar.MouseUp+=(s,e)=>{ if(e.Button==MouseButtons.Right) { UpdateChrome(); menu.Show(bar,e.Location); } };
            bar.MouseDoubleClick+=(s,e)=>{ if(e.Button==MouseButtons.Left) ToggleMaximize(); };
            tabStrip.BackColor=BackColor; bar.Controls.Add(tabStrip);
            for(int i=0;i<clients.Count;i++) CreateClientTab(i);
            addClient.Click+=(s,e)=>{ BuildAddMenu(); addMenu.Show(addClient,new Point(0,addClient.Height)); };
            tabOverflow.Click+=(s,e)=>{
                overflowMenu.Items.Clear();
                foreach(int i in tabOrder) {
                    if(IsClientClosed(i)) continue;
                    int index=i;
                    overflowMenu.Items.Add(new ToolStripMenuItem(tabs[i].Text.Replace("&","&&"),null,(a,b)=>{ SelectClient(index); BeginConnect(index,true); SavePreferences(); }){Checked=i==selected});
                }
                overflowMenu.Show(tabOverflow,new Point(0,tabOverflow.Height));
            };
            navigationBack.Click+=(s,e)=>{ WebPane pane; if(webPanes.TryGetValue(selected,out pane)) pane.GoBack(); else InvokeDiscordControl("Go back"); };
            navigationForward.Click+=(s,e)=>{ WebPane pane; if(webPanes.TryGetValue(selected,out pane)) pane.GoForward(); else InvokeDiscordControl("Go forward"); };
            bar.Controls.AddRange(new Control[]{addClient,tabOverflow,navigationBack,navigationForward});
            foreach(var button in new[]{addClient,tabOverflow,navigationBack,navigationForward}) tips.SetToolTip(button,button.AccessibleName);
            minimize.Click+=(s,e)=>WindowState=FormWindowState.Minimized;
            maximize.Click+=(s,e)=>ToggleMaximize(); close.Click+=(s,e)=>Close();
            tips.SetToolTip(minimize,"Minimize"); tips.SetToolTip(maximize,"Maximize / Restore"); tips.SetToolTip(close,"Close Messenger Dock");
            bar.Controls.AddRange(new Control[]{minimize,maximize,close});
            tabAnimation.Tick+=(s,e)=>AdvanceTabAnimation();
            bar.Resize+=(s,e)=>LayoutChrome();
            menu.BackColor=Chrome.Color("#22211e"); menu.ForeColor=ForeColor; menu.Font=new Font("Segoe UI Variable Text",9.5f); menu.ShowImageMargin=false; menu.Padding=new Padding(S(6));
            connectItem.Click+=(s,e)=>BeginConnect(selected,true);
            menu.Items.Add(connectItem);
            renameItem.Click+=(s,e)=>RenameDiscord(); menu.Items.Add(renameItem);
            reloadItem.Click+=(s,e)=>{ WebPane pane; if(webPanes.TryGetValue(selected,out pane)) pane.Reload(); }; menu.Items.Add(reloadItem);
            browserItem.Click+=(s,e)=>{ WebPane pane; if(webPanes.TryGetValue(selected,out pane)) pane.OpenInBrowser(); }; menu.Items.Add(browserItem);
            closeTabItem.Click+=(s,e)=>CloseClient(selected); menu.Items.Add(closeTabItem);
            foreach(var popup in new[]{addMenu,overflowMenu}) {
                popup.BackColor=menu.BackColor; popup.ForeColor=ForeColor; popup.Font=menu.Font; popup.ShowImageMargin=false;
            }
            var snapMenu=new ToolStripMenuItem("Snap to corner");
            string[] corners={"Top left","Top right","Bottom left","Bottom right"};
            for(int i=0;i<4;i++) { int corner=i; snapMenu.DropDownItems.Add(corners[i],null,(s,e)=>SnapToCorner(corner)); }
            menu.Items.Add(new ToolStripSeparator()); menu.Items.Add(snapMenu);
            viewport.Dock=DockStyle.Fill; viewport.BackColor=BackColor;
            empty.Dock=DockStyle.Fill; empty.TextAlign=ContentAlignment.MiddleCenter; empty.ForeColor=ForeColor;
            header.Controls.Add(bar);
            viewport.Controls.Add(empty);
            if(profiles.Any(p=>p!=null && p.PasswordManager)) {vault=new VaultControl(passwordVaultPath,preferences.Vault??(preferences.Vault=new VaultOptions()),()=>SavePreferences());vault.Visible=false;viewport.Controls.Add(vault);}
            for(int i=0;i<profiles.Count;i++) if(IsWebClient(i)) { var pane=new WebPane(WebSites.Find(profiles[i].Web)); int tabIndex=i; pane.IconChanged+=(s,e)=>{ if(tabIndex<tabs.Count) tabs[tabIndex].Invalidate(); }; webPanes[i]=pane; viewport.Controls.Add(pane); }
            if(profiles.Any(p=>p!=null && p.Notes)) {notes=new NotesControl(preferences.NotesUrl,preferences.NotesHost,persistenceEnabled,uiScale);notes.Visible=false;viewport.Controls.Add(notes);}
            Controls.Add(viewport); Controls.Add(headerSlot);BuildRecovery();
            LayoutChrome();
            Resize+=(s,e)=>{ if(WindowState==FormWindowState.Minimized && vault!=null) vault.LockVault(); maximize.Maximized=WindowState==FormWindowState.Maximized; maximize.Invalidate(); Fit();if(WindowState==FormWindowState.Minimized && preferences.MinimizeToTray && tray!=null)BeginInvoke((Action)HideToTray); };
            viewport.Resize+=(s,e)=>Fit();
            LocationChanged+=(s,e)=>Fit();
            // Ordinary owner notifications and menu dismissal do not reset
            // input. WndProc handles an actual return from another application
            // synchronously, before a mouse selection can start.
            Shown+=(s,e)=>{
                int dark=1; Native.DwmSetWindowAttribute(Handle,20,ref dark,4);
                // Keep Windows' resize/Snap styles without rendering another
                // non-client frame or shadow outside the tightly fitted apps.
                int corner=1,noBorder=-2,compositedFrame=2;
                // Keep composition enabled so DWMWA_BORDER_COLOR can suppress
                // the accent outline instead of falling back to a classic edge.
                Native.DwmSetWindowAttribute(Handle,2,ref compositedFrame,4);
                Native.DwmSetWindowAttribute(Handle,33,ref corner,4);
                Native.DwmSetWindowAttribute(Handle,34,ref noBorder,4);
                InstallTabShortcuts();
                Process.Start(new ProcessStartInfo(Application.ExecutablePath,"--watch "+Process.GetCurrentProcess().Id+" "+recoveryFile) {UseShellExecute=false,CreateNoWindow=true});
                for(int i=0;i<clients.Count;i++) if(!IsClientClosed(i)) BeginConnect(i,true);
                if(!IsClientClosed(selected)) SelectClient(selected); else UpdateChrome();
                if(preferences.Maximized) WindowState=FormWindowState.Maximized;
                SyncHeader();
                // The saved selection is already selected, so SelectClient
                // does not perform its usual focus handoff on first launch.
                // Run after all synchronous attachments and startup sizing.
                QueueClientInputReset();
                timer.Interval=750; timer.Tick+=(a,b)=>Poll(); timer.Start();
            };
            FormClosing+=(s,e)=>{if(!exitRequested && preferences.CloseToTray && e.CloseReason==CloseReason.UserClosing){e.Cancel=true;SavePreferences();HideToTray();}else Shutdown();};
        }
        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr handle);
        int S(float value) { return (int)Math.Round(value*uiScale); }
        bool AnyMenuVisible() { return menu.Visible || addMenu.Visible || overflowMenu.Visible; }
        void CreateClientTab(int index) {
            var tab=new TabButton(TabLabel(index),index==1,IsVaultClient(index)) {Mail=IsMailClient(index),Notes=IsNotesClient(index),BlueDial=IsBlueDialClient(index),T3=IsT3Client(index),Donut=IsDonutClient(index),Web=IsWebClient(index)?WebSites.Find(profiles[index].Web):null};
            tab.Font=new Font("Segoe UI Variable Text",9f); tabs.Add(tab); if(!tabOrder.Contains(index)) tabOrder.Add(index); tabStrip.Controls.Add(tab);
            tab.ReorderMoved+=(s,e)=>DragTab(index,tab.PointToScreen(e.Location));
            tab.ReorderFinished+=(s,e)=>{ EndTabDrag(); SavePreferences(); };
            tab.CloseRequested+=(s,e)=>CloseClient(index);
            tab.Click+=(s,e)=>{ SelectClient(index); BeginConnect(index,true); };
            tab.MouseUp+=(s,e)=>{ if(e.Button==MouseButtons.Middle) { CloseClient(index); return; } if(e.Button==MouseButtons.Right) { SelectClient(index); UpdateChrome(); menu.Show(tab,e.Location); } };
        }
        public static List<int> NormalizeTabOrder(IEnumerable<int> saved,int count) {
            return (saved ?? Enumerable.Empty<int>()).Where(i=>i>=0 && i<count).Concat(Enumerable.Range(0,count)).Distinct().ToList();
        }
        void DragTab(int index,Point screenPoint) {
            draggingTab=index; settlingTabs=false;
            var point=tabStrip.PointToClient(screenPoint);
            draggedTabLeft=point.X-tabs[index].DragAnchorX;
            tabs[index].Reordering=true; tabs[index].BringToFront(); tabs[index].Invalidate();
            // Scroll clipped tabs into reach without changing the active client.
            if(point.X<S(24)) tabOffset=Math.Max(0,tabOffset-S(24));
            else if(point.X>tabStrip.Width-S(24)) tabOffset+=S(24);
            LayoutChrome();
            var visible=tabOrder.Where(i=>!IsClientClosed(i)).ToList();
            int source=visible.IndexOf(index),target=source;
            // Cross a neighbor's midpoint before swapping, avoiding oscillation
            // when account names give adjacent tabs different widths.
            while(target+1<visible.Count && point.X>tabTargets[visible[target+1]].Left+tabTargets[visible[target+1]].Width/2) target++;
            while(target>0 && point.X<tabTargets[visible[target-1]].Left+tabTargets[visible[target-1]].Width/2) target--;
            if(target==source) return;
            int neighbor=visible[target];
            tabOrder.Remove(index);
            tabOrder.Insert(tabOrder.IndexOf(neighbor)+(target>source?1:0),index);
            LayoutChrome();
        }
        void EndTabDrag() {
            bool completedDrag=draggingTab>=0;
            if(completedDrag) { tabs[draggingTab].Reordering=false; tabs[draggingTab].Invalidate(); }
            draggingTab=-1; settlingTabs=true; LayoutChrome();
            // Chromium can retain its HWND focus while its renderer loses input
            // during cross-process mouse capture. Finish the native mouse-up
            // first, then deliver a fresh focus transition for this user action.
            if(completedDrag){NormalizePinnedOrder();LayoutChrome();QueueClientInputReset();}
        }
        public static int EaseTabPosition(int current,int target) {
            int delta=target-current;
            return Math.Abs((long)delta)<=1?target:current+(int)Math.Ceiling(Math.Abs(delta)*.32)*Math.Sign(delta);
        }
        void AdvanceTabAnimation() {
            bool moving=false;
            foreach(var pair in tabTargets) {
                int index=pair.Key; if(index==draggingTab || IsClientClosed(index)) continue;
                var target=pair.Value; int next=EaseTabPosition(tabs[index].Left,target.X);
                tabs[index].Bounds=new Rectangle(next,target.Y,target.Width,target.Height);
                if(next!=target.X) moving=true;
            }
            if(!moving && draggingTab<0) { settlingTabs=false; tabAnimation.Stop(); }
        }
        void LayoutChrome() {
            int height=S(32), width=S(36), right=bar.ClientSize.Width;
            close.Bounds=new Rectangle(right-width,0,width,height); maximize.Bounds=new Rectangle(right-width*2,0,width,height);
            minimize.Bounds=new Rectangle(right-width*3,0,width,height);
            navigationBack.Bounds=new Rectangle(S(6),0,S(30),height); navigationForward.Bounds=new Rectangle(S(36),0,S(30),height);
            navigationBack.Visible=navigationForward.Visible=(IsDiscordClient(selected) && !profiles[selected].Phoenix) || IsWebClient(selected);
            int start=S(76), total=0;
            var widths=tabs.Select((t,i)=>IsClientClosed(i)?0:Math.Max(S(94),Math.Min(S(360),TextRenderer.MeasureText(t.Text,t.Font,Size.Empty,TextFormatFlags.NoPadding|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix).Width+S(66)))).ToArray();
            foreach(int tabWidth in widths) if(tabWidth>0) total+=tabWidth+S(4);
            right=minimize.Left-S(8);
            // Names that do not fit are cut with "...": the longest ones shrink to one shared width (not below about
            // "REAL..." wide), so every tab keeps part of its name. Only if that still does not fit do the last tabs
            // become icons, one at a time from the end, and the list arrow is the last resort.
            var wasCompact=tabs.Select(t=>t.Compact).ToArray();
            foreach(var t in tabs) t.Compact=false;
            int room=right-start-S(32);
            if(total>room) {
                var open=tabOrder.Where(i=>widths[i]>0).ToList();
                var full=(int[])widths.Clone();
                for(int icons=0;icons<=open.Count;icons++) {
                    var named=open.Take(open.Count-icons).ToList();
                    int fixedWidth=icons*S(38), cap=named.Select(i=>full[i]).DefaultIfEmpty(0).Max();
                    Func<int,int> sum=c=>fixedWidth+named.Sum(i=>Math.Min(full[i],c)+S(4));
                    while(cap>S(100) && sum(cap)>room) cap--;
                    if(sum(cap)>room && icons<open.Count) continue;
                    foreach(int i in named) widths[i]=Math.Min(full[i],cap);
                    foreach(int i in open.Skip(open.Count-icons)) { widths[i]=S(34); tabs[i].Compact=true; }
                    total=sum(cap);
                    break;
                }
            }
            for(int i=0;i<tabs.Count;i++) if(tabs[i].Compact!=wasCompact[i]) tabs[i].Invalidate();
            bool overflow=total+S(32)>right-start;
            int plusX=Math.Min(start+total+S(2),right-S(28));
            addClient.Bounds=new Rectangle(plusX,S(2),S(28),S(28));
            tabOverflow.Bounds=new Rectangle(plusX-S(28),S(2),S(26),S(28)); tabOverflow.Visible=overflow;
            tabStrip.Bounds=new Rectangle(start,0,Math.Max(1,(overflow?tabOverflow.Left:plusX)-start-S(4)),height);
            int activeLeft=tabOrder.TakeWhile(i=>i!=selected).Select(i=>widths[i]).Where(w=>w>0).Sum(w=>w+S(4)), activeRight=activeLeft+widths[selected];
            tabOffset=Math.Max(0,Math.Min(tabOffset,Math.Max(0,total-tabStrip.Width)));
            if(draggingTab<0 && widths[selected]>0 && activeLeft<tabOffset) tabOffset=activeLeft;
            if(draggingTab<0 && widths[selected]>0 && activeRight>tabOffset+tabStrip.Width) tabOffset=Math.Max(0,activeRight-tabStrip.Width);
            int x=-tabOffset;
            tabTargets.Clear();
            foreach(int i in tabOrder) {
                tabs[i].Visible=widths[i]>0; if(widths[i]==0) continue;
                var target=new Rectangle(x,S(3),widths[i],S(26)); tabTargets[i]=target;
                if(i==draggingTab) tabs[i].Bounds=new Rectangle(Math.Max(0,Math.Min(draggedTabLeft,Math.Max(0,tabStrip.Width-widths[i]))),S(2),widths[i],S(26));
                else if(draggingTab>=0 || settlingTabs) tabs[i].Bounds=new Rectangle(tabs[i].Left,target.Y,target.Width,target.Height);
                else tabs[i].Bounds=target;
                x+=widths[i]+S(4);
            }
            if(draggingTab>=0 || settlingTabs) tabAnimation.Start();
        }
        NativeHeaderLayout DiscordLayout() {
            return new NativeHeaderLayout {Height=S(32),NavigationWidth=S(76),SystemWidth=S(108),UtilityWidth=0};
        }
        bool IsEmbeddedClient(IntPtr hwnd) {
            return (Native.GetStyle(hwnd,-16).ToInt64()&0x40000000L)!=0 && Native.GetParent(hwnd)==Handle;
        }
        void ReownHeader() {
            if(closing || header.IsDisposed) return;
            // Embedded Discord shares the host's clipping boundary. Telegram
            // remains a native owned window and must own the header itself.
            var client=clients[selected]!=null&&!IsClientClosed(selected)?new IntPtr(clients[selected].Handle):IntPtr.Zero;
            var owner=client!=IntPtr.Zero && !IsEmbeddedClient(client)?client:Handle;
            if(Native.GetStyle(header.Handle,-8)!=owner) Native.SetStyle(header.Handle,-8,owner);
        }
        static bool IsPresented(IntPtr hwnd) {
            int cloaked;
            return Native.IsWindowVisible(hwnd) && (Native.DwmGetWindowAttribute(hwnd,14,out cloaked,4)!=0 || cloaked==0);
        }
        void SyncHeader() {
            if(closing || !Visible || header.IsDisposed) return;
            if(WindowState==FormWindowState.Minimized) { header.Hide(); return; }
            header.Synchronizing=true;try {
            int desired=DiscordLayout().Height;
            if(headerSlot.Height!=desired) headerSlot.Height=desired;
            // Keep the switcher outside Chromium's child-window composition
            // hierarchy. A managed child Form can occlude/freeze the native
            // compositor or interfere with its activation and editor focus.
            var location=headerSlot.PointToScreen(Point.Empty);
            var bounds=new Rectangle(location,headerSlot.ClientSize);
            bool resized=header.Size!=bounds.Size;
            if(header.Bounds!=bounds) header.Bounds=bounds;
            ReownHeader(); LayoutChrome();
            if(resized || !header.Visible) {
                var region=Native.CreateRectRgn(0,0,header.Width,header.Height);
                if(Native.SetWindowRgn(header.Handle,region,true)==0) Native.DeleteObject(region);
            }
            if(!header.Visible)header.Show(this);
            ReownHeader();
            Native.SetWindowPos(header.Handle,IntPtr.Zero,location.X,location.Y,header.Width,header.Height,0x0010);
            }finally{header.Synchronizing=false;}
        }
        public static int HeaderHeightFromButtons(Rectangle window,IEnumerable<Rectangle> buttons,int dpi) {
            int slack=(int)Math.Round(4*dpi/96f), limit=(int)Math.Round(80*dpi/96f);
            var topButtons=buttons.Where(r=>r.Width>0 && r.Height>0 && Math.Abs(r.Top-window.Top)<=slack && r.Bottom<=window.Top+limit).ToArray();
            if(topButtons.Length<2) return 0;
            int height=(int)Math.Round((topButtons.Max(r=>r.Bottom)-window.Top)*96f/dpi);
            return height>=24 && height<=64?height:0;
        }
        void MeasureClientTitle(int index) {
            var saved=clients[index];
            if(saved==null || saved.MeasuringTitle || saved.TitleAttempts>=3) return;
            saved.MeasuringTitle=true; saved.TitleAttempts++;
            var hwnd=new IntPtr(saved.Handle);
            Task.Factory.StartNew(()=>{
                int height=0;
                try {
                    Native.Rect before,after;
                    if(Native.GetWindowRect(hwnd,out before)) {
                        var names=new[]{"Minimise","Minimize","Maximise","Maximize","Close"};
                        var conditions=names.Select(n=>(Condition)new PropertyCondition(AutomationElement.NameProperty,n)).ToArray();
                        var buttons=AutomationElement.FromHandle(hwnd).FindAll(TreeScope.Descendants,new AndCondition(new PropertyCondition(AutomationElement.ProcessIdProperty,saved.ProcessId),new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button),new OrCondition(conditions)));
                        var rectangles=new List<Rectangle>();
                        foreach(AutomationElement button in buttons) {
                            var rect=button.Current.BoundingRectangle;
                            if(!rect.IsEmpty) rectangles.Add(Rectangle.FromLTRB((int)Math.Round(rect.Left),(int)Math.Round(rect.Top),(int)Math.Round(rect.Right),(int)Math.Round(rect.Bottom)));
                        }
                        if(Native.GetWindowRect(hwnd,out after) && before.Left==after.Left && before.Top==after.Top && before.Right==after.Right && before.Bottom==after.Bottom)
                            height=HeaderHeightFromButtons(Rectangle.FromLTRB(before.Left,before.Top,before.Right,before.Bottom),rectangles,(int)Native.GetDpiForWindow(hwnd));
                    }
                } catch(Exception ex) { Storage.Log(ex); }
                if(!closing && IsHandleCreated) try { BeginInvoke((Action)(()=>{
                    saved.MeasuringTitle=false;
                    if(clients[index]!=saved || height==0) return;
                    saved.TitleAttempts=3;
                    if(saved.NativeTitleDip!=height) { saved.NativeTitleDip=height; FitClient(index,false); if(index==selected) SyncHeader(); }
                    if(profiles[index].TitleBarHeightDip!=height) { profiles[index].TitleBarHeightDip=height; SavePreferences(); }
                })); } catch(InvalidOperationException) {}
            });
        }
        public static Condition DiscordControlCondition(int processId,string name) {
            return new AndCondition(new PropertyCondition(AutomationElement.ProcessIdProperty,processId),
                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button),
                new PropertyCondition(AutomationElement.NameProperty,name));
        }
        int invokingDiscordControl;
        void InvokeDiscordControl(string name) {
            if(closing || selected==1 || clients[selected]==null) return;
            var saved=clients[selected];
            // Owned native windows expose the dock header in their UIA tree.
            // Never invoke our own equally named button (which calls us again).
            if(saved.ProcessId==Process.GetCurrentProcess().Id || Interlocked.CompareExchange(ref invokingDiscordControl,1,0)!=0) return;
            int index=selected;
            var hwnd=new IntPtr(saved.Handle);
            var hostHandle=Handle; var headerHandle=header.Handle;
            Task.Factory.StartNew(()=>{
                try {
                    var element=AutomationElement.FromHandle(hwnd).FindFirst(TreeScope.Descendants,DiscordControlCondition(saved.ProcessId,name));
                    object pattern;
                    var foreground=Native.GetForegroundWindow();
                    if(!closing && selected==index && clients[index]==saved && saved.Matches()
                        && (foreground==hwnd || foreground==hostHandle || foreground==headerHandle)
                        && element!=null && element.Current.ProcessId==saved.ProcessId
                        && element.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)) ((InvokePattern)pattern).Invoke();
                } catch(Exception ex) { Storage.Log(ex); }
                finally { Interlocked.Exchange(ref invokingDiscordControl,0); }
            });
        }
        void ToggleMaximize() {
            MaximizedBounds=Screen.FromHandle(Handle).WorkingArea;
            WindowState=WindowState==FormWindowState.Maximized?FormWindowState.Normal:FormWindowState.Maximized;
            QueueClientInputReset();
        }
        void DragHeader(object sender,MouseEventArgs e) {
            if(e.Button!=MouseButtons.Left) return;
            movingWindow=true;
            try {
                Native.SetForegroundWindow(Handle); Native.ReleaseCapture();
                Native.SendMessage(Handle,0x00A1,new IntPtr(2),IntPtr.Zero);
            } finally { movingWindow=false; Fit(); }
        }
        public static Rectangle CornerBounds(Rectangle work,int corner) {
            int middleX=work.Left+work.Width/2,middleY=work.Top+work.Height/2;
            bool right=(corner&1)!=0,bottom=(corner&2)!=0;
            return Rectangle.FromLTRB(right?middleX:work.Left,bottom?middleY:work.Top,right?work.Right:middleX,bottom?work.Bottom:middleY);
        }
        void SnapToCorner(int corner) {
            var target=CornerBounds(Screen.FromHandle(Handle).WorkingArea,corner);
            movingWindow=true;
            try { WindowState=FormWindowState.Normal; Bounds=target; } finally { movingWindow=false; Fit(); QueueClientInputReset(); }
        }
        static byte[] CaptureRegion(IntPtr hwnd) {
            var region=Native.CreateRectRgn(0,0,0,0);
            try {
                if(Native.GetWindowRgn(hwnd,region)==0) return null;
                uint size=Native.GetRegionData(region,0,null); if(size==0) return null;
                var bytes=new byte[size]; Native.GetRegionData(region,size,bytes); return bytes;
            } finally { Native.DeleteObject(region); }
        }
        public static DiscordProfile InstalledDiscord(string folder,string exe,string name) {
            string root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),folder);
            return new DiscordProfile {Name=name,Folder=root,Executable=exe,Updater=Path.Combine(root,"Update.exe")};
        }
        // Mailspring installs per-user with the same Squirrel layout as
        // Discord (Update.exe beside versioned app-* folders), so the mail tab
        // reuses the regular desktop-client launch and discovery path.
        public static DiscordProfile InstalledMail() {
            var profile=InstalledDiscord("Mailspring","mailspring.exe","Mail"); profile.Mail=true; return profile;
        }
        // T3 Code is an Electron app installed per user without Squirrel's Update.exe,
        // so its tab starts the executable directly and docks its main window like Mail.
        public const string T3Name="T3 Code";
        public static DiscordProfile InstalledT3() {
            string root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","t3code");
            return new DiscordProfile {Name=T3Name,Folder=root,Executable=Path.Combine(root,"T3 Code (Beta).exe"),T3=true};
        }
        // Donut is the EVE fleet launcher (donut.exe, a Rust/egui app; source in the donut.spherein.space project,
        // launcher-rs). Its tab starts the release build and docks its main window, titled "Donut". The same exe
        // also opens a "Donut - donut.spherein.space" site window, which is never docked. Until the owner swaps
        // over, the running launcher may still be the pre-rename sphere-launcher.exe (window "Sphere") from the
        // same folder: that one is docked too, so the tab never starts a second launcher beside it. Closing the
        // tab sends WM_CLOSE, and Donut then hands its hosts to a headless copy of itself (they keep running).
        public const string DonutName="Donut";
        public static DiscordProfile InstalledDonut() {
            string root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),"Desktop","Infrastructure","donut.spherein.space","launcher-rs","target","release");
            return new DiscordProfile {Name=DonutName,Folder=root,Executable=Path.Combine(root,"donut.exe"),Donut=true};
        }
        public static bool IsDonutWindow(DiscordProfile profile,string executable,string title) {
            if(String.IsNullOrEmpty(executable)) return false;
            bool renamed=String.Equals(Path.GetFileName(executable),"sphere-launcher.exe",StringComparison.OrdinalIgnoreCase);
            var probe=renamed?new DiscordProfile {Folder=profile.Folder,Executable=Path.Combine(profile.Folder,"sphere-launcher.exe")}:profile;
            if(!MatchesProfile(probe,executable)) return false;
            return title==(renamed?"Sphere":DonutName);
        }
        // Every Discord tab runs Discord Phoenix, Discord's native (Rust) client, with the Sunbird
        // plugin layer (sunbird.tools) loaded into it. Phoenix installs to %LOCALAPPDATA%\DiscordPhoenix\app
        // and keeps its data beside it; Sunbird's launcher and phoenix.dll live in %LOCALAPPDATA%\Sunbird.
        // The first tab runs that install through the official launcher, which also updates Sunbird.
        // Every other account gets a hard-linked copy of the app folder (no extra disk) and its own data
        // folder (LIBDISCORD_DATA_DIR), started with --multi-instance: Sunbird's launcher recognises a
        // running Discord by its exact path, and Phoenix reopens the account each data folder last used.
        // Login tokens stay in the Windows credential store, one entry per Discord user id.
        public static string LocalAppData { get { return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData); } }
        public static string PhoenixApp { get { return Path.Combine(LocalAppData,"DiscordPhoenix","app"); } }
        public static string SunbirdFolder { get { return Path.Combine(LocalAppData,"Sunbird"); } }
        public static string SunbirdLauncher { get { return Path.Combine(SunbirdFolder,"sunbird.exe"); } }
        public static string SunbirdLoader { get { return Path.Combine(SunbirdFolder,"phoenix.dll"); } }
        // Sunbird's launcher built from source: released launchers up to 0.8.0 always start the main
        // install. Used only until the official launcher reads SUNBIRD_DISCORD (checked on every launch).
        public static string SunbirdAccountLauncher { get { return Path.Combine(SunbirdFolder,"dock","phoenix-inject.exe"); } }
        // Phoenix draws a 32 DIP strip (back, forward, the page title) above its content. The dock crops
        // it like Electron Discord's title bar and hides its own back/forward buttons, which drive
        // Electron Discord's buttons through UI Automation and cannot reach Phoenix's.
        public const int PhoenixTitleDip=32;
        public const string PhoenixWindowClass="Zed::Window";
        static readonly string[] PhoenixNames={"Discord.exe","DiscordDevelopment.exe","DiscordCanary.exe","DiscordPTB.exe"};
        // Phoenix's executable in an app folder. Package 2.0.2 renamed Discord.exe to DiscordDevelopment.exe.
        public static string PhoenixExecutable(string app) {
            return PhoenixNames.Select(n=>Path.Combine(app,n)).Where(File.Exists).OrderByDescending(f=>File.GetLastWriteTimeUtc(f)).FirstOrDefault();
        }
        public static DiscordProfile InstalledPhoenix(string name) {
            string app=PhoenixApp;
            return new DiscordProfile {Name=name,Phoenix=true,Folder=app,Executable=PhoenixExecutable(app)??Path.Combine(app,"Discord.exe"),Updater=""};
        }
        public static string PhoenixAccountRoot(DiscordProfile profile) {
            Guid id;
            if(!Guid.TryParseExact(profile.InstanceId,"N",out id)) throw new ArgumentException("Invalid Discord account profile.");
            return Path.Combine(Storage.Folder,"PhoenixAccounts",id.ToString("N"));
        }
        // Turns an account profile into a Phoenix account. A new InstanceId gives a new account;
        // an existing one (a tab from the Serein dock) keeps its tab, name and colour.
        public static DiscordProfile UsePhoenix(DiscordProfile profile) {
            string root=PhoenixAccountRoot(profile);
            profile.Phoenix=true;profile.Serein=false;profile.Folder=Path.Combine(root,"app");profile.Executable=Path.Combine(profile.Folder,"Discord.exe");profile.DataFolder=Path.Combine(root,"data");profile.Updater="";
            profile.TitleBarHeightDip=profile.ContentTitleBarHeightDip=0;profile.InstanceProcessId=0;profile.InstanceProcessStartUtcTicks=0;
            return profile;
        }
        // Tabs saved by the Serein dock: the shared first tab becomes the main Phoenix install,
        // every account tab a Phoenix account with its old identity.
        public static DiscordProfile MigrateSerein(DiscordProfile profile) {
            if(profile==null || !profile.Serein) return profile;
            if(String.IsNullOrEmpty(profile.InstanceId)) {
                var main=InstalledPhoenix(profile.Name);main.Closed=profile.Closed;main.Pinned=profile.Pinned;main.Accent=profile.Accent;main.Removed=profile.Removed;
                main.LaunchAtStartup=profile.LaunchAtStartup;main.StartupConfigured=profile.StartupConfigured;return main;
            }
            return UsePhoenix(profile);
        }
        // Saved tabs hold full per-user paths. When the Windows profile folder is renamed those stop existing, and
        // the tab reports an installed app as "not found" and cannot dock its running window. Point such a tab at
        // the same folder under the current profile.
        public static DiscordProfile RehomeProfile(DiscordProfile profile) {
            const string marker="\\AppData\\Local\\";
            if(profile==null || String.IsNullOrEmpty(profile.Folder) || Directory.Exists(profile.Folder)) return profile;
            int at=profile.Folder.IndexOf(marker,StringComparison.OrdinalIgnoreCase); if(at<0) return profile;
            string old=profile.Folder.Substring(0,at+marker.Length);
            string current=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData).TrimEnd('\\')+"\\";
            if(String.Equals(old,current,StringComparison.OrdinalIgnoreCase)) return profile;
            Func<string,string> move=path=>!String.IsNullOrEmpty(path) && path.StartsWith(old,StringComparison.OrdinalIgnoreCase)?current+path.Substring(old.Length):path;
            profile.Folder=move(profile.Folder);profile.Executable=move(profile.Executable);profile.Updater=move(profile.Updater);profile.DataFolder=move(profile.DataFolder);
            return profile;
        }
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern bool CreateHardLink(string link,string target,IntPtr security);
        // Brings an account's app folder in line with the main install: hard links where possible (same
        // volume), copies otherwise. Files the main install dropped are removed. Runs only while that
        // account's Phoenix is stopped, since a running exe cannot be replaced.
        public static void SyncPhoenixCopy(string source,string copy) {
            if(!Directory.Exists(source)) throw new DirectoryNotFoundException("Discord Phoenix is not installed. Install it, then click Retry.");
            Directory.CreateDirectory(copy);
            var wanted=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(string file in Directory.GetFiles(source,"*",SearchOption.AllDirectories)) {
                string rel=file.Substring(source.TrimEnd('\\').Length+1);wanted.Add(rel);
                var from=new FileInfo(file);var to=new FileInfo(Path.Combine(copy,rel));
                if(to.Exists && to.Length==from.Length && to.LastWriteTimeUtc==from.LastWriteTimeUtc) continue;
                Directory.CreateDirectory(to.DirectoryName);
                if(to.Exists) to.Delete();
                if(!CreateHardLink(to.FullName,from.FullName,IntPtr.Zero)) {File.Copy(from.FullName,to.FullName);File.SetLastWriteTimeUtc(to.FullName,from.LastWriteTimeUtc);}
            }
            foreach(string file in Directory.GetFiles(copy,"*",SearchOption.AllDirectories))
                if(!wanted.Contains(file.Substring(copy.TrimEnd('\\').Length+1))) try{File.Delete(file);}catch(IOException){}catch(UnauthorizedAccessException){}
        }
        // A launcher from aa9c5bc on reads SUNBIRD_DISCORD, so it can start an account's own copy.
        public static bool LauncherTakesInstall(string launcher) {
            try {
                var bytes=File.ReadAllBytes(launcher);var key=System.Text.Encoding.ASCII.GetBytes("SUNBIRD_DISCORD");
                // Rust packs string literals back to back, so only the name itself is matched.
                for(int i=0;i<=bytes.Length-key.Length;i++){int k=0;while(k<key.Length&&bytes[i+k]==key[k])k++;if(k==key.Length)return true;}
            } catch(IOException){} catch(UnauthorizedAccessException){}
            return false;
        }
        public static int PhoenixProcessId(DiscordProfile profile) { return PhoenixProcessIds(profile).FirstOrDefault(); }
        public static List<int> PhoenixProcessIds(DiscordProfile profile) {
            var ids=new List<int>();
            foreach(var process in Process.GetProcesses()) using(process) {
                if(!PhoenixNames.Any(n=>String.Equals(process.ProcessName+".exe",n,StringComparison.OrdinalIgnoreCase)))continue;
                if(MatchesProfile(profile,Native.ProcessExe(process.Id)))ids.Add(process.Id);
            }
            return ids;
        }
        // Sunbird's launcher runs for a moment before the account's Discord.exe exists, so a second click in that
        // time saw no process and started a second copy on the same data folder. The dock docked one and the other
        // stayed a loose window (2026-12-23, after a hang had queued the clicks). One launch at a time per account:
        // wait while its launcher runs (a minute at most), and a little longer for one that hands over to an update.
        sealed class PhoenixLaunch { public Process Launcher; public DateTime At; }
        static readonly Dictionary<string,PhoenixLaunch> phoenixLaunches=new Dictionary<string,PhoenixLaunch>(StringComparer.Ordinal);
        static bool LauncherRunning(PhoenixLaunch launch) { try{return launch.Launcher!=null && !launch.Launcher.HasExited;}catch(InvalidOperationException){return false;}catch(System.ComponentModel.Win32Exception){return false;} }
        public static bool LaunchPending(bool launcherRunning,TimeSpan age) { return age<TimeSpan.FromSeconds(launcherRunning?60:10); }
        public static bool LaunchPhoenixOnce(DiscordProfile profile,Func<Process> start) {
            if(PhoenixProcessId(profile)!=0) return false;
            PhoenixLaunch last;
            if(phoenixLaunches.TryGetValue(profile.InstanceId,out last)) {
                if(LaunchPending(LauncherRunning(last),DateTime.UtcNow-last.At)) return false;
                if(last.Launcher!=null) last.Launcher.Dispose();
                phoenixLaunches.Remove(profile.InstanceId);
            }
            phoenixLaunches[profile.InstanceId]=new PhoenixLaunch {Launcher=start(),At=DateTime.UtcNow};
            return true;
        }
        // After an account is stopped its next launch need not wait, unless a launcher is still about to start it.
        public static void ForgetPhoenixLaunch(DiscordProfile profile) {
            PhoenixLaunch last;
            if(!phoenixLaunches.TryGetValue(profile.InstanceId,out last) || LauncherRunning(last)) return;
            if(last.Launcher!=null) last.Launcher.Dispose();
            phoenixLaunches.Remove(profile.InstanceId);
        }
        // T3 Code's colours and a tidier DM list for every Discord tab: phoenix-theme\ next to the dock holds the
        // theme, Sunbird plugins (*.wasm: desktop-themes, which themes need, and no-ads, which hides the Nitro,
        // Shop and Quests rows) and plugins.json, the plugins to turn on with their settings. Each Sunbird home
        // gets them on launch. A plugin is turned on there once (dock-plugins.txt records it), so turning it
        // off in Sunbird, or choosing another theme, is kept.
        public static string PhoenixLookFolder { get { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"phoenix-theme"); } }
        public static string MainSunbirdHome { get { return Path.Combine(LocalAppData,"DiscordPhoenix","sunbird"); } }
        public const string PhoenixThemeFile="t3-newsmap.theme.css";
        public static void SeedPhoenixLook(string home,string look) {
            try {
                if(!Directory.Exists(look)) return;
                Directory.CreateDirectory(home);
                string theme=Path.Combine(look,PhoenixThemeFile);
                if(File.Exists(theme)) {
                    Directory.CreateDirectory(Path.Combine(home,"themes"));
                    string themeCopy=Path.Combine(home,"themes",PhoenixThemeFile);
                    if(!File.Exists(themeCopy) || File.ReadAllText(themeCopy)!=File.ReadAllText(theme)) File.Copy(theme,themeCopy,true);
                    if(!File.Exists(Path.Combine(home,"themes.json"))) File.WriteAllText(Path.Combine(home,"themes.json"),"{\"active\":\""+PhoenixThemeFile+"\"}");
                }
                foreach(string plugin in Directory.GetFiles(look,"*.wasm")) {
                    string pluginCopy=Path.Combine(home,"plugins",Path.GetFileName(plugin));
                    if(!File.Exists(pluginCopy)) {Directory.CreateDirectory(Path.GetDirectoryName(pluginCopy));File.Copy(plugin,pluginCopy);}
                }
                string template=Path.Combine(look,"plugins.json");
                if(File.Exists(template)) SeedPluginChoices(home,File.ReadAllText(template),new HashSet<string>(Directory.GetFiles(Path.Combine(home,"plugins"),"*.wasm").Select(Path.GetFileNameWithoutExtension),StringComparer.OrdinalIgnoreCase));
            } catch(IOException){} catch(UnauthorizedAccessException){} catch(ArgumentException){} catch(InvalidOperationException){}
        }
        // Adds each plugin the template turns on (and its settings, where none were chosen) to the home's
        // plugins.json, once per plugin and only when its .wasm is there.
        static void SeedPluginChoices(string home,string templateJson,HashSet<string> installed) {
            var json=new System.Web.Script.Serialization.JavaScriptSerializer();
            var template=json.DeserializeObject(templateJson) as Dictionary<string,object> ?? new Dictionary<string,object>();
            string choicesFile=Path.Combine(home,"plugins.json"),recordFile=Path.Combine(home,"dock-plugins.txt");
            Dictionary<string,object> choices=null;
            if(File.Exists(choicesFile)) try{choices=json.DeserializeObject(File.ReadAllText(choicesFile)) as Dictionary<string,object>;}catch(ArgumentException){}
            if(choices==null) choices=new Dictionary<string,object>();
            var seeded=new HashSet<string>(File.Exists(recordFile)?File.ReadAllLines(recordFile).Where(l=>l.Trim()!=""):new string[0],StringComparer.OrdinalIgnoreCase);
            Func<Dictionary<string,object>,string,List<string>> names=(d,k)=>{object v;return d.TryGetValue(k,out v) && v is object[]?((object[])v).Select(x=>Convert.ToString(x)).ToList():new List<string>();};
            Func<Dictionary<string,object>,string,Dictionary<string,object>> section=(d,k)=>{object v;return d.TryGetValue(k,out v)?v as Dictionary<string,object>:null;};
            var enabled=names(choices,"enabled");var disabled=names(choices,"disabled");
            var settings=section(choices,"settings") ?? new Dictionary<string,object>();var templateSettings=section(template,"settings") ?? new Dictionary<string,object>();
            bool changed=false;
            foreach(string plugin in names(template,"enabled")) {
                if(seeded.Contains(plugin) || !installed.Contains(plugin)) continue;
                seeded.Add(plugin);changed=true;
                if(!disabled.Contains(plugin) && !enabled.Contains(plugin)) enabled.Add(plugin);
                var wanted=section(templateSettings,plugin);if(wanted==null) continue;
                var have=section(settings,plugin) ?? new Dictionary<string,object>();
                foreach(var pair in wanted) if(!have.ContainsKey(pair.Key)) have[pair.Key]=pair.Value;
                settings[plugin]=have;
            }
            if(!changed) return;
            choices["enabled"]=enabled.ToArray();if(disabled.Count>0) choices["disabled"]=disabled.ToArray();if(settings.Count>0) choices["settings"]=settings;
            File.WriteAllText(choicesFile,json.Serialize(choices));
            File.WriteAllLines(recordFile,seeded.OrderBy(s=>s,StringComparer.OrdinalIgnoreCase));
        }
        public static ProcessStartInfo PhoenixStartInfo(DiscordProfile profile) { return PhoenixStartInfo(profile,PhoenixApp,SunbirdLauncher,SunbirdAccountLauncher,SunbirdLoader,MainSunbirdHome,PhoenixLookFolder); }
        public static ProcessStartInfo PhoenixStartInfo(DiscordProfile profile,string mainApp,string launcher,string accountLauncher,string loader,string mainHome=null,string look=null) {
            bool account=!String.IsNullOrEmpty(profile.InstanceId);
            if(look!=null) SeedPhoenixLook(account?Path.Combine(profile.DataFolder,"sunbird"):mainHome,look);
            if(account) SyncPhoenixCopy(mainApp,profile.Folder);
            string exe=PhoenixExecutable(profile.Folder);
            if(exe==null) throw new FileNotFoundException("Discord Phoenix is not installed. Install it, then click Retry.");
            profile.Executable=exe;
            ProcessStartInfo start;
            if(!account) start=File.Exists(launcher)?new ProcessStartInfo(launcher):new ProcessStartInfo(exe);
            else {
                // --no-tray: the dock already has a tab per account, so extra tray icons only add clutter.
                const string flags="--multi-instance --no-tray";
                if(File.Exists(launcher) && LauncherTakesInstall(launcher)) start=new ProcessStartInfo(launcher,"-- "+flags);
                else if(File.Exists(accountLauncher) && File.Exists(loader)) start=new ProcessStartInfo(accountLauncher,"\""+loader+"\" -- "+flags);
                else start=new ProcessStartInfo(exe,flags);
                Directory.CreateDirectory(profile.DataFolder);
                // Sunbird restarts Discord (after an update, or Ctrl+R) without these arguments, and release
                // builds ignore Phoenix's DISCORD_DESKTOP_* switches. Each data folder has its own instance
                // lock, so a restarted account still runs beside the others; it only gains a tray icon.
                start.EnvironmentVariables["SUNBIRD_DISCORD"]=profile.Folder;
                start.EnvironmentVariables["LIBDISCORD_DATA_DIR"]=profile.DataFolder;
                start.EnvironmentVariables["PHOENIX_HOME"]=Path.Combine(profile.DataFolder,"sunbird");
            }
            start.UseShellExecute=false;start.CreateNoWindow=true;start.WorkingDirectory=Path.GetDirectoryName(start.FileName);
            return start;
        }
        public static string DiscordLabel(DiscordProfile profile) {
            return String.IsNullOrWhiteSpace(profile.Name)?"Discord":"Discord - "+profile.Name.Trim();
        }
        public static bool SameClient(DiscordProfile a,DiscordProfile b) {
            if(!String.IsNullOrEmpty(a.InstanceId)||!String.IsNullOrEmpty(b.InstanceId)) return !String.IsNullOrEmpty(a.InstanceId)&&String.Equals(a.InstanceId,b.InstanceId,StringComparison.Ordinal);
            return String.Equals(a.Folder,b.Folder,StringComparison.OrdinalIgnoreCase) && String.Equals(Path.GetFileName(a.Executable),Path.GetFileName(b.Executable),StringComparison.OrdinalIgnoreCase);
        }
        public static bool MatchesProfile(DiscordProfile profile,string executable) {
            if(String.IsNullOrEmpty(executable) || !String.Equals(Path.GetFileName(profile.Executable),Path.GetFileName(executable),StringComparison.OrdinalIgnoreCase)) return false;
            if(String.IsNullOrEmpty(profile.Folder)) return false;
            if(InFolder(executable,profile.Folder)) return true;
            // The same folder can be reached through a junction (an old user-profile path, or the
            // Documents\ChatGPT junction), and Windows reports a process by the path it was started from.
            return InFolder(RealPath(Path.GetDirectoryName(executable))+Path.DirectorySeparatorChar,RealPath(profile.Folder));
        }
        static bool InFolder(string path,string folder) { return path.StartsWith(folder.TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase); }
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateFile(string name,uint access,uint share,IntPtr security,uint disposition,uint flags,IntPtr template);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern uint GetFinalPathNameByHandle(IntPtr file,System.Text.StringBuilder path,uint size,uint flags);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
        static readonly Dictionary<string,string> realPaths=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        // A folder's path with junctions resolved; the path itself when it cannot be opened.
        public static string RealPath(string folder) {
            if(String.IsNullOrEmpty(folder)) return folder;
            lock(realPaths) {
                string real;
                if(realPaths.TryGetValue(folder,out real)) return real;
                real=folder;
                var handle=CreateFile(folder,0,7,IntPtr.Zero,3,0x02000000,IntPtr.Zero); // any share mode, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS
                if(handle!=new IntPtr(-1)) {
                    try {
                        var text=new System.Text.StringBuilder(1024);
                        uint length=GetFinalPathNameByHandle(handle,text,(uint)text.Capacity,0);
                        if(length>0 && length<text.Capacity) { real=text.ToString(); if(real.StartsWith(@"\\?\UNC\"))real=@"\\"+real.Substring(8); else if(real.StartsWith(@"\\?\"))real=real.Substring(4); }
                    } finally { CloseHandle(handle); }
                    if(realPaths.Count>256) realPaths.Clear();
                    realPaths[folder]=real; // Only cache folders that exist, so a later install is still found.
                }
                return real;
            }
        }
        public static string IsolatedDataRoot(DiscordProfile profile) {
            Guid id;
            if(!Guid.TryParseExact(profile.InstanceId,"N",out id)) throw new ArgumentException("Invalid Discord account profile.");
            return Path.Combine(Storage.Folder,"DiscordAccounts",id.ToString("N"));
        }
        public static string ResolveDiscordExecutable(DiscordProfile profile) {
            if(!String.IsNullOrEmpty(profile.Folder) && Directory.Exists(profile.Folder)) {
                var versions=new List<KeyValuePair<Version,string>>();
                foreach(string folder in Directory.GetDirectories(profile.Folder,"app-*")) {
                    Version version;
                    string file=Path.Combine(folder,Path.GetFileName(profile.Executable));
                    if(Version.TryParse(Path.GetFileName(folder).Substring(4),out version)&&File.Exists(file)) versions.Add(new KeyValuePair<Version,string>(version,file));
                }
                if(versions.Count>0)return versions.OrderByDescending(v=>v.Key).First().Value;
            }
            if(File.Exists(profile.Executable))return profile.Executable;
            throw new FileNotFoundException("Install regular Discord before adding an isolated account.");
        }
        public static bool IsIsolatedProcess(DiscordProfile profile,int processId) {
            if(String.IsNullOrEmpty(profile.InstanceId)||profile.InstanceProcessId!=processId||profile.InstanceProcessStartUtcTicks==0)return false;
            try {using(var process=Process.GetProcessById(processId))return !process.HasExited && process.StartTime.ToUniversalTime().Ticks==profile.InstanceProcessStartUtcTicks && MatchesProfile(profile,Native.ProcessExe(processId));}catch{return false;}
        }
        public static void InitializeDiscordData(string directory) {
            // Let the desktop client choose its normal startup route. Forcing
            // the website's /login route can leave desktop profiles blank.
            // Never overwrite an existing profile's settings or sessions.
            if(Directory.Exists(directory))return;
            Directory.CreateDirectory(directory);
            const string initialSettings="{\"WEBAPP_ENDPOINT\":\"https://discord.com\",\"IS_MAXIMIZED\":false,\"IS_MINIMIZED\":false}";
            using(var file=new FileStream(Path.Combine(directory,"settings.json"),FileMode.CreateNew,FileAccess.Write,FileShare.None))
            using(var writer=new StreamWriter(file,new System.Text.UTF8Encoding(false)))writer.Write(initialSettings);
        }
        public static ProcessStartInfo IsolatedStartInfo(DiscordProfile profile) {
            return CreateIsolatedStartInfo(profile,ResolveDiscordExecutable(profile));
        }
        static ProcessStartInfo CreateIsolatedStartInfo(DiscordProfile profile,string executable) {
            var start=new ProcessStartInfo(executable,"--multi-instance --disable-gpu-compositing --user-data-dir=\""+Path.Combine(IsolatedDataRoot(profile),"discord")+"\"") {UseShellExecute=false,WorkingDirectory=Path.GetDirectoryName(executable),WindowStyle=ProcessWindowStyle.Normal};
            start.EnvironmentVariables["DISCORD_USER_DATA_DIR"]=IsolatedDataRoot(profile);
            start.EnvironmentVariables["VENCORD_USER_DATA_DIR"]=Path.Combine(IsolatedDataRoot(profile),"VencordData");
            return start;
        }
        void AddIsolatedDiscord() {
            if(PhoenixExecutable(PhoenixApp)==null){MessageBox.Show(this,"Install Discord Phoenix first (see sunbird.tools), then add the account.","Discord",MessageBoxButtons.OK,MessageBoxIcon.Information);return;}
            editingLabel=true;
            try {using(var dialog=new RenameDialog("Account "+(profiles.Count(p=>p!=null&&!String.IsNullOrEmpty(p.InstanceId))+1),uiScale)) {
                if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                // A new data folder opens on an account already signed in on this PC; switch it with
                // Phoenix's own Add account, and that folder keeps the new account from then on.
                AddDiscord(UsePhoenix(new DiscordProfile {Name=dialog.AccountName,InstanceId=Guid.NewGuid().ToString("N")}));
            }}finally{editingLabel=false;}
        }
        void SavePreferences(Rectangle r) {
            if(!persistenceEnabled)return;
            Storage.Save("preferences.xml",new Preferences {X=r.X,Y=r.Y,Width=r.Width,Height=r.Height,Selected=selected,ActiveDiscord=activeDiscord,Maximized=WindowState==FormWindowState.Maximized,TelegramClosed=telegramClosed,TabOrder=tabOrder.ToList(),PasswordsEnabled=preferences.PasswordsEnabled,MailEnabled=preferences.MailEnabled,T3Enabled=preferences.T3Enabled,NotesEnabled=preferences.NotesEnabled,WebTabsEnabled=preferences.WebTabsEnabled,BlueDialEnabled=preferences.BlueDialEnabled,NotesUrl=preferences.NotesUrl,NotesHost=preferences.NotesHost,HideTaskbarButton=preferences.HideTaskbarButton,CloseToTray=preferences.CloseToTray,MinimizeToTray=preferences.MinimizeToTray,StartWithWindows=preferences.StartWithWindows,Vault=preferences.Vault,DiscordProfiles=profiles.Where(p=>p!=null).ToList()});
        }
        void SavePreferences() { SavePreferences(WindowState==FormWindowState.Normal?Bounds:RestoreBounds); }
        void RenameDiscord() {
            int index=activeDiscord;
            editingLabel=true;
            try {
                using(var dialog=new RenameDialog(profiles[index].Name,uiScale)) {
                    if(dialog.ShowDialog(this)==DialogResult.OK) { profiles[index].Name=dialog.AccountName; SavePreferences(); UpdateChrome(); }
                }
            } finally { editingLabel=false; }
        }
        void BuildAddMenu() {
            addMenu.Items.Clear();
            addMenu.Items.Add(new ToolStripMenuItem("New Discord account...",null,(s,e)=>AddIsolatedDiscord()));
            addMenu.Items.Add(new ToolStripMenuItem("Manage accounts...",null,(s,e)=>ShowAccountManager()));
            var savedAccounts=tabOrder.Where(i=>IsClientClosed(i) && IsDiscordClient(i) && !profiles[i].Removed && !String.IsNullOrEmpty(profiles[i].InstanceId)).ToList();
            if(savedAccounts.Count>0) {
                addMenu.Items.Add(new ToolStripSeparator());
                foreach(int i in savedAccounts) {
                    int index=i;
                    addMenu.Items.Add(new ToolStripMenuItem("Reopen "+ClientLabel(i).Replace("&","&&"),null,(s,e)=>OpenClientTab(index)));
                }
            }
            var otherTabs=tabOrder.Where(i=>IsClientClosed(i) && !IsDiscordClient(i)).ToList();
            if(otherTabs.Count>0) {
                addMenu.Items.Add(new ToolStripSeparator());
                foreach(int i in otherTabs) {
                    int index=i;
                    addMenu.Items.Add(new ToolStripMenuItem("Reopen "+ClientLabel(i).Replace("&","&&"),null,(s,e)=>OpenClientTab(index)));
                }
            }
        }
        void AddDiscord(DiscordProfile profile) {
            int existing=profiles.FindIndex(p=>p!=null && SameClient(p,profile));
            if(existing>=0) { OpenClientTab(existing); return; }
            profiles.Add(profile); names.Add("Discord"); clients.Add(null); deadlines.Add(DateTime.MinValue); CreateClientTab(clients.Count-1);
            themedClient=-1; ApplyTheme(); SelectClient(clients.Count-1); BeginConnect(selected,true); SavePreferences();
        }
        void PersistClients() { if(!persistenceEnabled)return;var records=clients.Where(c=>c!=null).ToList();Storage.Save(recoveryFile,records);Storage.Save("recovery.xml",records); }
        // Phoenix keeps two hidden full-size overlay windows of the same class as its app window (topmost,
        // click-through, never activated). After a dock restart they came first in the window order, and the
        // dock showed and docked one of them: the tab stayed empty and the real Discord window floated over
        // the dock. A click-through or never-activated window is not an app's main window.
        public static bool IsOverlayWindow(long exStyle) { return (exStyle & (0x00000020L|0x08000000L))!=0; } // WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        // A minimized window measures 158 x 26 at -32000, so the size test above never took one. Phoenix restarts
        // itself after a crash with its window minimized (HBG, 2026-12-15): the tab could not find it again, even
        // through Retry. Judge a minimized window by the size it restores to; docking restores it.
        public static bool RestoredRect(IntPtr h,out Native.Rect rect) {
            if(Native.IsIconic(h)) {
                var p=new Native.Placement {Length=Marshal.SizeOf(typeof(Native.Placement))};
                if(Native.GetWindowPlacement(h,ref p)) { rect=p.Normal; return true; }
            }
            return Native.GetWindowRect(h,out rect);
        }
        IntPtr Find(int index) {
            if(IsBlueDialClient(index)) {
                IntPtr phone=IntPtr.Zero;
                Native.EnumWindows((h,d)=>{
                    if(Native.GetStyle(h,-8)!=IntPtr.Zero || !BlueDialClient.IsMainWindow(h))return true;
                    phone=h;return false;
                },IntPtr.Zero);
                return phone;
            }
            var matches=new List<IntPtr>();
            var exes=new Dictionary<int,string>(); // one lookup per process, not per window
            Native.EnumWindows((h,d)=>{
                int processId;Native.GetWindowThreadProcessId(h,out processId);
                string executable;
                if(!exes.TryGetValue(processId,out executable)) exes[processId]=executable=Native.ProcessExe(processId);
                bool match=index==1?String.Equals(Path.GetFileNameWithoutExtension(executable),"Telegram",StringComparison.OrdinalIgnoreCase):IsDonutClient(index)?IsDonutWindow(profiles[index],executable,Native.Title(h)):MatchesProfile(profiles[index],executable);
                // A Phoenix account runs from its own folder, so its path alone identifies it.
                if(index!=1 && match && !profiles[index].Phoenix) {
                    if(!String.IsNullOrEmpty(profiles[index].InstanceId))match=IsIsolatedProcess(profiles[index],processId);
                    else if(profiles.Where(p=>p!=null).Any(p=>IsIsolatedProcess(p,processId)))match=false;
                }
                // Phoenix also owns hidden tray, IME and Sunbird windows; only its app window is docked.
                if(match && index!=1 && profiles[index].Phoenix && Native.ClassName(h)!=PhoenixWindowClass) match=false;
                if(match && !clients.Any(c=>c!=null && c.Handle==h.ToInt64())) matches.Add(h);
                return true;
            },IntPtr.Zero);
            // Prefer the main window rather than an updater or a popup.
            foreach(var h in matches) {
                long style=Native.GetStyle(h,-16).ToInt64();
                if(IsOverlayWindow(Native.GetStyle(h,-20).ToInt64())) continue;
                Native.Rect rect;
                // Telegram keeps a hidden, DWM-cloaked Qt window while in the
                // tray. Attaching it bypasses Telegram's own show/activation
                // path and leaves an empty client. Launch/activate the app first.
                bool isolated=index!=1 && !String.IsNullOrEmpty(profiles[index].InstanceId);
                // Mailspring's account-setup window is a fixed-size dialog.
                // Only its resizable main window is docked; setup stays a
                // normal window until an account exists.
                if(IsMailClient(index) && (style & 0x00050000)!=0x00050000) continue;
                bool mainCandidate=(style & 0x40000000)==0 && (isolated || ((style & 0x00C00000)!=0 && (style & 0x000a0000)!=0)) && RestoredRect(h,out rect) && rect.Right-rect.Left>400 && rect.Bottom-rect.Top>300;
                // Closing an isolated tab can leave Discord in its tray. Its
                // verified process still owns the saved account; restore that
                // main window instead of waiting forever for visible discovery.
                if(isolated && mainCandidate && !IsPresented(h))Native.ShowWindow(h,4);
                if(mainCandidate && IsPresented(h))return h;
            }
            return IntPtr.Zero;
        }
        void BeginConnect(int index,bool launch) {
            if(IsVaultClient(index) || IsNotesClient(index) || IsWebClient(index)) return;
            if(IsClientClosed(index) || clients[index]!=null) return;
            bool awaitingBlueDial=IsBlueDialClient(index)&&deadlines[index]>DateTime.Now;
            if(awaitingBlueDial){TryAttach(index);return;}
            connectionErrors.Remove(index);
            deadlines[index]=DateTime.Now.AddSeconds(index!=1 && !String.IsNullOrEmpty(profiles[index].InstanceId)?180:35);
            if(TryAttach(index)) return;
            if(launch) {
                try {
                    string path;
                    if(IsBlueDialClient(index)) BlueDialClient.Launch();
                    else if(index!=1) {
                        var profile=profiles[index];
                        if(!String.IsNullOrEmpty(profile.InstanceId)) {
                            // Never attach an arbitrary regular Discord process to
                            // an isolated account, or launch the same profile twice.
                            // Phoenix starts through Sunbird's launcher, so its process is recorded when its window docks.
                            if(profile.Phoenix) LaunchPhoenixOnce(profile,()=>Process.Start(PhoenixStartInfo(profile)));
                            else if(!IsIsolatedProcess(profile,profile.InstanceProcessId)) {
                                InitializeDiscordData(Path.Combine(IsolatedDataRoot(profile),"discord"));
                                using(var process=Process.Start(IsolatedStartInfo(profile))) {
                                    profile.InstanceProcessId=process.Id;
                                    profile.InstanceProcessStartUtcTicks=process.StartTime.ToUniversalTime().Ticks;
                                }
                                SavePreferences();
                            }
                        }
                        else if(profile.Phoenix) using(Process.Start(PhoenixStartInfo(profile))) {}
                        else if(!String.IsNullOrEmpty(profile.Updater) && File.Exists(profile.Updater))
                            Process.Start(new ProcessStartInfo(profile.Updater,"--processStart "+Path.GetFileName(profile.Executable)) {UseShellExecute=true});
                        else if(File.Exists(profile.Executable)) Process.Start(new ProcessStartInfo(profile.Executable){UseShellExecute=true});
                        else throw new FileNotFoundException(profile.T3?"T3 Code was not found. Install it, then click Retry.":profile.Donut?"Donut was not found. Build it (cargo build --release in launcher-rs), then click Retry.":profile.Mail?"Mailspring was not found. Install Mailspring, then click Retry.":"This Discord client was not found. Add its installed executable from Discord clients.");
                    } else {
                        path=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),"Telegram Desktop","Telegram.exe");
                        if(!File.Exists(path)) throw new FileNotFoundException("Telegram was not found. Open its desktop client, then click Connect.");
                        Process.Start(new ProcessStartInfo(path){UseShellExecute=true});
                    }
                } catch(Exception ex) { deadlines[index]=DateTime.MinValue; Storage.Log(ex);connectionErrors[index]=IsBlueDialClient(index)?ex.Message:IsT3Client(index)?"T3 Code could not be started. Check that it is installed, then retry.":IsDonutClient(index)?ex.Message:IsMailClient(index)?"Mailspring could not be started. Check that it is installed, then retry.":profiles[index]!=null&&profiles[index].Phoenix?ex.Message:"The desktop client could not be started. Check that Discord is installed, then retry."; status.Text=ex.Message; }
            }
            UpdateChrome();
        }
        bool TryAttach(int index) {
            if(IsVaultClient(index) || IsNotesClient(index) || IsWebClient(index)) return false;
            var h=Find(index);
            return h!=IntPtr.Zero && IsResponsive(h) && AttachClientWindow(index,h);
        }
        [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr hwnd,uint message,IntPtr wp,IntPtr lp,uint flags,uint milliseconds,out IntPtr result);
        // Docking a window makes a dozen calls that each wait for the app to answer, on the dock's own thread.
        // An app that is still starting (or stuck) held the whole dock frozen for as long as it was busy.
        // Ask first, briefly; a busy window is left alone and the next poll tries again.
        static bool IsResponsive(IntPtr hwnd) {
            IntPtr result; return SendMessageTimeout(hwnd,0,IntPtr.Zero,IntPtr.Zero,0x0002,250,out result)!=IntPtr.Zero; // WM_NULL, SMTO_ABORTIFHUNG
        }
        bool AttachClientWindow(int index,IntPtr h) {
            var p=new Native.Placement {Length=Marshal.SizeOf(typeof(Native.Placement))};
            if(!Native.GetWindowPlacement(h,ref p)) return false;
            int pid; Native.GetWindowThreadProcessId(h,out pid);
            int cloaked; Native.DwmGetWindowAttribute(h,14,out cloaked,4);
            var saved=new SavedClient {Name=names[index],Handle=h.ToInt64(),ProcessId=pid,Executable=Native.Exe(h),Style=Native.GetStyle(h,-16).ToInt64(),ExStyle=Native.GetStyle(h,-20).ToInt64(),Owner=Native.GetStyle(h,-8).ToInt64(),Placement=p,Region=CaptureRegion(h),WasHidden=!Native.IsWindowVisible(h),WasCloaked=(cloaked&1)!=0};
            // Mailspring uses a standard caption, removed with the frame styles.
            if(IsBlueDialClient(index)) saved.WasHidden=false; // A cold dock launch starts hidden; restore standalone on exit.
            saved.NativeTitleDip=index==1?24:IsMailClient(index)||IsT3Client(index)||IsDonutClient(index)||IsBlueDialClient(index)?0:profiles[index].Phoenix?PhoenixTitleDip:profiles[index].TitleBarHeightDip>0?profiles[index].TitleBarHeightDip:48;
            saved.CaptureFrame();
            clients[index]=saved; PersistClients();
            // Sunbird's launcher starts Phoenix, so the account's process is known only now. Restart and
            // Quit in the account manager stop exactly this process.
            if(index!=1 && profiles[index].Phoenix && !String.IsNullOrEmpty(profiles[index].InstanceId) && profiles[index].InstanceProcessId!=pid)
                try{using(var process=Process.GetProcessById(pid)){profiles[index].InstanceProcessId=pid;profiles[index].InstanceProcessStartUtcTicks=process.StartTime.ToUniversalTime().Ticks;}SavePreferences();}catch(Exception error){Storage.Log(error);}
            try {
                // Normalize a maximized/minimized native window without taking
                // foreground focus before fitting it into the dock.
                if((saved.Style & (0x01000000L|0x20000000L))!=0) Native.ShowWindow(h,4);
                Native.ShowWindow(h,0);
                long style=(saved.Style & ~(0x40000000L|0x00C00000L|0x00040000L|0x00080000L|0x00020000L|0x00010000L|0x01000000L|0x20000000L))|0x80000000L;
                Native.SetStyle(h,-16,new IntPtr(style));
                // Strip the native outer/client-edge effects as well as its
                // taskbar entry; the embedded content owns the whole viewport.
                long exStyle=saved.ExStyle & ~(0x00040000L|0x00000100L|0x00000200L|0x00000001L|0x00020000L);
                if(IsBlueDialClient(index))exStyle|=0x80; // WS_EX_TOOLWINDOW removes its independent Alt+Tab and taskbar entries.
                Native.SetStyle(h,-20,new IntPtr(exStyle));
                Native.SetStyle(h,-8,Handle);
                // Suppress the native side/bottom frame for every client. The
                // shared header is owned by the selected client, keeping it
                // above Electron without relying on the client's outer frame.
                saved.HideFrame(!IsT3Client(index));
                if(Native.GetStyle(h,-8)!=Handle) throw new InvalidOperationException("Windows could not dock "+names[index]+". Run both apps with the same permissions as Messenger Dock.");
                FitClient(index,true);
                deadlines[index]=DateTime.MinValue;
                if(index==selected) { SyncHeader(); Native.SetWindowPos(h,IsEmbeddedClient(h)?IntPtr.Zero:header.Handle,0,0,0,0,0x0053); }
                if(index!=selected) Native.ShowWindow(h,0);
                connectedAt[index]=DateTime.UtcNow;connectionErrors.Remove(index);FinishClientAttachment(index); return true;
            } catch(Exception ex) { saved.Restore(); clients[index]=null; PersistClients(); deadlines[index]=DateTime.MinValue; Storage.Log(ex); status.Text=ex.Message; return false; }
        }
        void FinishClientAttachment(int index) {
            UpdateChrome(); if(IsDiscordClient(index) && !profiles[index].Phoenix) MeasureClientTitle(index);
            // Also cover a selected client that becomes available after Shown,
            // such as an app that was launched rather than already running.
            if(index==selected) QueueClientInputReset();
        }
        void Poll() {
            if(closing) return;
            ApplyTaskbarButton();
            if(RestoreAroundSurfacedClient()) return;
            CheckConnectionHealth();
            bool pollLateClients=++lateClientTicks%4==0;
            for(int i=0;i<clients.Count;i++) {
                // A docked window that is gone means its app closed or restarted itself (Phoenix after a crash,
                // Telegram after an update). Look for its next window straight away, as a launch does.
                if(clients[i]!=null && !clients[i].Matches()) { clients[i]=null; connectedAt.Remove(i); PersistClients(); if(!IsClientClosed(i)) deadlines[i]=DateTime.Now.AddSeconds(180); }
                if(clients[i]==null && !IsClientClosed(i) && deadlines[i]>DateTime.Now) TryAttach(i);
                // Mailspring replaces its setup window with the main window
                // once an account is added, and relaunches after updating.
                // A Phoenix account can take minutes to come back from a crash.
                // Keep watching at a slow cadence so the tab docks it unprompted.
                // Donut's window comes back on its own when a successor takes supervision back.
                else if(clients[i]==null && (IsMailClient(i)||IsT3Client(i)||IsDonutClient(i)||IsBlueDialClient(i)||IsPhoenixClient(i)) && !IsClientClosed(i) && pollLateClients && TryAttach(i)) connectionErrors.Remove(i);
                // Native toolkits may reshow their surface after a frame/parent change.
                if((i!=selected||IsClientClosed(i)) && clients[i]!=null && Native.IsWindowVisible(new IntPtr(clients[i].Handle))) Native.ShowWindow(new IntPtr(clients[i].Handle),0);
                if(IsDiscordClient(i) && !profiles[i].Phoenix && clients[i]!=null && clients[i].TitleAttempts<3 && !clients[i].MeasuringTitle) MeasureClientTitle(i);
                if(clients[i]!=null && (IsMailClient(i)||IsT3Client(i))) AlignSurface(new IntPtr(clients[i].Handle));
            }
            // An app that closes or restarts itself (Telegram after an update) destroys the window that owned
            // the tab strip, and Windows then leaves the strip with no owner. The next click raised the dock
            // over its own tabs and window buttons, leaving a blank window. Give the strip back to the dock.
            if(Visible && WindowState!=FormWindowState.Minimized && !header.IsDisposed && header.IsHandleCreated && Native.GetStyle(header.Handle,-8)==IntPtr.Zero) SyncHeader();
            if(IsClientClosed(selected)){UpdateChrome();UpdateEdges();return;}
            if(clients[selected]!=null) {
                int cloaked;
                var handle=new IntPtr(clients[selected].Handle);
                if(Native.DwmGetWindowAttribute(handle,14,out cloaked,4)==0 && cloaked!=0) {
                    Native.SetStyle(header.Handle,-8,Handle);
                    clients[selected].Restore(); clients[selected]=null; PersistClients();
                    BeginConnect(selected,true); SyncHeader();
                }
            }
            if(clients[selected]!=null && Visible && WindowState!=FormWindowState.Minimized && !Native.IsWindowVisible(new IntPtr(clients[selected].Handle))) { Native.ShowWindow(new IntPtr(clients[selected].Handle),4); RepaintPhoenix(selected); }
            // Restore layout without activation. SW_RESTORE (9) can interrupt
            // an editor in another app, especially during minimize/restore.
            if(WindowState!=FormWindowState.Minimized && clients[selected]!=null && Native.IsIconic(new IntPtr(clients[selected].Handle))) {
                Native.ShowWindow(new IntPtr(clients[selected].Handle),4); Fit(); RepaintPhoenix(selected);
            }
            // Discord may apply its saved size asynchronously after startup.
            // Recheck bounds without activation; FitClient does no work when
            // geometry already matches, preserving editor focus and selection.
            if(clients[selected]!=null && selected!=1 && Visible && WindowState!=FormWindowState.Minimized && !movingWindow && draggingTab<0)FitClient(selected,false);
            UpdateEdges();
            UpdateChrome();
        }
        int surfacedTicks;
        // Discord's tray icon, or launching Discord again, reshows a docked
        // client while the dock is minimized or in the tray. That left the
        // client floating without its tabs. Bring the dock back around it.
        // Two polls in a row, so a window mid-hide during minimize is ignored.
        bool RestoreAroundSurfacedClient() {
            if(Visible && WindowState!=FormWindowState.Minimized) { surfacedTicks=0; return false; }
            for(int i=0;i<clients.Count;i++) {
                if(clients[i]==null || IsClientClosed(i)) continue;
                var handle=new IntPtr(clients[i].Handle);
                if(!Native.IsWindowVisible(handle) || Native.IsIconic(handle)) continue;
                if(++surfacedTicks<2) return false;
                surfacedTicks=0; SelectClient(i); RestoreFromTray(); return true;
            }
            surfacedTicks=0; return false;
        }
        int edgeTicks;
        void UpdateEdges() {
            var client=selected>=0 && selected<clients.Count?clients[selected]:null;
            var h=client==null?IntPtr.Zero:new IntPtr(client.Handle);
            bool live=client!=null && stripsFor==selected && !IsVaultClient(selected) && !IsNotesClient(selected) && !IsWebClient(selected) && Visible && WindowState!=FormWindowState.Minimized
                && Native.IsWindowVisible(h) && !Native.IsIconic(h);
            ShowEdge(leftEdge,live?leftStrip:Rectangle.Empty,h,1);
            ShowEdge(rightEdge,live?rightStrip:Rectangle.Empty,h,-1);
            ShowEdge(bottomEdge,live?bottomStrip:Rectangle.Empty,h,2);
            ShowEdge(cornerEdge,live?cornerStrip:Rectangle.Empty,h,3);
            edgeTicks++;
        }
        void ShowEdge(EdgeCover cover,Rectangle strip,IntPtr owner,int look) {
            if(strip.IsEmpty) { if(cover.Visible) cover.Hide(); return; }
            if(!cover.Visible || edgeTicks%8==0) {
                // Take the app's colour from just inside the strip: the most common one down that column
                // (along the row just above it, for the bottom strip).
                if(look==2) {
                    var fresh=new Bitmap(strip.Width,1);
                    try { using(var g=Graphics.FromImage(fresh)) g.CopyFromScreen(strip.Left,strip.Top-2,0,0,new Size(strip.Width,1)); cover.ShowRow(fresh); }
                    catch { fresh.Dispose(); }
                }
                int x=look>0?strip.Right+1:strip.Left-2;
                var counts=new Dictionary<uint,int>();
                var dc=Native.GetDC(IntPtr.Zero);
                try { for(int k=1;k<=11;k++) { uint pixel=look==2?Native.GetPixel(dc,strip.Left+strip.Width*k/12,strip.Top-2):look==3?Native.GetPixel(dc,strip.Left-1-k,strip.Top+3):Native.GetPixel(dc,x,strip.Top+strip.Height*k/12); if(pixel!=0xFFFFFFFF) { int n; counts.TryGetValue(pixel,out n); counts[pixel]=n+1; } } }
                finally { Native.ReleaseDC(IntPtr.Zero,dc); }
                if(counts.Count>0) { uint best=counts.OrderByDescending(pair=>pair.Value).First().Key; var colour=Color.FromArgb((int)(best&0xFF),(int)((best>>8)&0xFF),(int)((best>>16)&0xFF)); if(cover.BackColor!=colour) cover.BackColor=colour; }
            }
            if(!cover.Visible) cover.Show();
            if(Native.GetStyle(cover.Handle,-8)!=owner) Native.SetStyle(cover.Handle,-8,owner); // above the app it covers
            if(cover.Bounds!=strip) Native.SetWindowPos(cover.Handle,IntPtr.Zero,strip.X,strip.Y,strip.Width,strip.Height,0x0014);
        }
        bool IsVaultClient(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].PasswordManager; }
        int lateClientTicks;
        bool IsBlueDialClient(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].BlueDial; }
        bool IsMailClient(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].Mail; }
        bool IsT3Client(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].T3; }
        bool IsDonutClient(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].Donut; }
        bool IsNotesClient(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].Notes; }
        bool IsWebClient(int index) { return index>=0 && index<profiles.Count && profiles[index]!=null && profiles[index].Web!=null && WebSites.Find(profiles[index].Web)!=null; }
        bool IsPhoenixClient(int index) { return IsDiscordClient(index) && profiles[index]!=null && profiles[index].Phoenix; }
        bool IsDiscordClient(int index) { return index>=0 && index<profiles.Count && index!=1 && !IsVaultClient(index) && !IsWebClient(index) && !IsMailClient(index) && !IsT3Client(index) && !IsDonutClient(index) && !IsNotesClient(index) && !IsBlueDialClient(index); }
        string ClientLabel(int index) { return IsVaultClient(index)?"Passwords":index==1?"Telegram":IsT3Client(index)?T3Name:IsDonutClient(index)?DonutName:IsMailClient(index)?"Mail":IsNotesClient(index)?"Notes":IsWebClient(index)?WebSites.Find(profiles[index].Web).Name:IsBlueDialClient(index)?BlueDialClient.DisplayName:DiscordLabel(profiles[index]); }
        // The tab already shows the Discord logo, so it carries only the account name; the title, tooltip and menus keep "Discord - ".
        string TabLabel(int index) { return IsDiscordClient(index)?DiscordTabLabel(profiles[index]):ClientLabel(index); }
        public static string DiscordTabLabel(DiscordProfile profile) { return String.IsNullOrWhiteSpace(profile.Name)?"Discord":profile.Name.Trim(); }
        bool IsClientClosed(int index) { return index==1?telegramClosed:profiles[index].Closed||profiles[index].Removed; }
        void OpenClientTab(int index) {
            if(index==1) telegramClosed=false; else profiles[index].Closed=false;
            SelectClient(index); BeginConnect(index,true); SavePreferences();
        }
        void CloseClient(int index,bool persist=true) {
            if(index<0 || index>=clients.Count || IsClientClosed(index)) return;
            WebPane closedPane; if(webPanes.TryGetValue(index,out closedPane)) closedPane.Stop();
            if(IsVaultClient(index) && vault!=null) vault.LockVault();
            if(index==1) telegramClosed=true; else profiles[index].Closed=true;
            var saved=clients[index]; deadlines[index]=DateTime.MinValue;
            if(saved!=null && IsBlueDialClient(index)) {
                // Keep calls, drafts, and the native session alive when the tab is closed.
                if(saved.Matches())Native.ShowWindow(new IntPtr(saved.Handle),0);
            } else if(saved!=null) {
                clients[index]=null;
                if(saved.Matches()) {
                    saved.Restore(false);
                    Native.PostMessage(new IntPtr(saved.Handle),0x0010,IntPtr.Zero,IntPtr.Zero);
                }
                PersistClients();
            }
            if(selected==index) {
                int next=tabOrder.Where(i=>!IsClientClosed(i)).OrderBy(i=>Math.Abs(tabOrder.IndexOf(i)-tabOrder.IndexOf(index))).DefaultIfEmpty(-1).First();
                if(next>=0) SelectClient(next);
            }
            if(IsClientClosed(activeDiscord)) activeDiscord=Enumerable.Range(0,clients.Count).FirstOrDefault(i=>IsDiscordClient(i) && !IsClientClosed(i));
            UpdateChrome(); LayoutChrome(); SyncHeader();
            if(persist) SavePreferences();
        }
        readonly TabShortcutState tabShortcutState=new TabShortcutState();
        Native.KeyboardProc keyboardCallback;
        IntPtr keyboardHook;
        bool IsDockForeground() {
            var foreground=Native.GetForegroundWindow();
            return foreground!=IntPtr.Zero && (foreground==Handle || foreground==header.Handle || Native.GetAncestor(foreground,3)==Handle);
        }
        void InstallTabShortcuts() {
            keyboardCallback=(code,message,data)=>{
                if(code>=0) {
                    uint msg=(uint)message.ToInt64();
                    if(msg==0x100 || msg==0x104 || msg==0x101 || msg==0x105) {
                        uint key=(uint)Marshal.ReadInt32(data); int command;
                        bool down=msg==0x100 || msg==0x104;
                        if(tabShortcutState.Handle(key,down,!closing && !editingLabel && !AnyMenuVisible() && IsDockForeground(),out command)) {
                            if(command!=Int32.MinValue) Native.PostMessage(Handle,0x8004,new IntPtr(command),IntPtr.Zero);
                            return new IntPtr(1);
                        }
                    }
                }
                return Native.CallNextHookEx(keyboardHook,code,message,data);
            };
            keyboardHook=Native.SetWindowsHookEx(13,keyboardCallback,Native.GetModuleHandle(null),0);
            if(keyboardHook==IntPtr.Zero) Storage.Log(new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error(),"Could not enable tab shortcuts"));
        }
        public static int TabForShortcut(int selected,IEnumerable<int> visibleTabs,int command) {
            var order=visibleTabs.ToList();
            if(order.Count==0) return -1;
            if(command>=0) return command<order.Count?order[command]:-1;
            int current=order.IndexOf(selected);
            if(command==-1) return order[(current+1)%order.Count];
            if(command==-2) return order[(current<0?order.Count:current+order.Count-1)%order.Count];
            return -1;
        }
        void SelectTabShortcut(int command) {
            if(IsDockForeground()) StepTab(command);
        }
        // Also asked for by the Stream Deck (0x8008), whatever has focus.
        void StepTab(int command) {
            if(closing || editingLabel || AnyMenuVisible()) return;
            int target=TabForShortcut(selected,tabOrder.Where(i=>!IsClientClosed(i)),command);
            if(target<0) return;
            SelectClient(target); BeginConnect(target,true); SavePreferences();
        }
        void SelectClient(int index) {
            if(index<0 || index>=clients.Count || IsClientClosed(index)) return;
            bool changed=selected!=index;
            if(changed && IsVaultClient(selected) && vault!=null) vault.LockVault();
            WebPane leaving; if(changed && webPanes.TryGetValue(selected,out leaving)) leaving.Rest();
            selected=index;
            if(IsDiscordClient(index)) activeDiscord=index;
            if(IsVaultClient(index) || IsNotesClient(index) || IsWebClient(index)) {
                for(int i=0;i<clients.Count;i++) if(clients[i]!=null) Native.ShowWindow(new IntPtr(clients[i].Handle),0);
                ApplyTheme();UpdateChrome();
                if(Visible && WindowState!=FormWindowState.Minimized) {SyncHeader();Native.SetForegroundWindow(Handle);if(IsNotesClient(index))notes.Open();else if(IsWebClient(index))webPanes[index].Open();else vault.FocusVault();}
                return;
            }
            ApplyTheme();
            if(!Visible || WindowState==FormWindowState.Minimized) { UpdateChrome(); LayoutChrome(); return; }
            // Prepare the incoming window while it is hidden. Commit visibility
            // and stacking together so no intermediate empty/incorrect size appears.
            if(clients[index]!=null) FitClient(index,false);
            UpdateChrome(); SyncHeader();
            bool committed=false;
            var batch=Native.BeginDeferWindowPos(clients.Count+1);
            if(batch!=IntPtr.Zero) {
                for(int i=0;i<clients.Count && batch!=IntPtr.Zero;i++) if(clients[i]!=null)
                    batch=Native.DeferWindowPos(batch,new IntPtr(clients[i].Handle),i==index && !IsEmbeddedClient(new IntPtr(clients[i].Handle))?header.Handle:IntPtr.Zero,0,0,0,0,i==index?0x0053u:0x0097u);
                if(batch!=IntPtr.Zero) batch=Native.DeferWindowPos(batch,header.Handle,IntPtr.Zero,0,0,0,0,0x0053);
                if(batch!=IntPtr.Zero) committed=Native.EndDeferWindowPos(batch);
            }
            if(!committed) {
                if(clients[index]!=null) Native.SetWindowPos(new IntPtr(clients[index].Handle),IsEmbeddedClient(new IntPtr(clients[index].Handle))?IntPtr.Zero:header.Handle,0,0,0,0,0x0053);
                for(int i=0;i<clients.Count;i++) if(i!=index && clients[i]!=null) Native.ShowWindow(new IntPtr(clients[i].Handle),0);
            }
            // Commit visibility separately for children and owned top-level
            // windows: Windows cannot batch different parent hierarchies.
            for(int i=0;i<clients.Count;i++) if(i!=index && clients[i]!=null && Native.IsWindowVisible(new IntPtr(clients[i].Handle))) Native.ShowWindow(new IntPtr(clients[i].Handle),0);
            if(clients[index]!=null && !Native.IsWindowVisible(new IntPtr(clients[index].Handle))) Native.ShowWindow(new IntPtr(clients[index].Handle),4);
            if(changed) RepaintPhoenix(index);
            if(changed) FocusClient(true);
        }
        // Phoenix (GPUI) does not draw a new frame when a hidden window is shown again: it waits for input or
        // a resize, so a tab switched back to stayed blank. A one-pixel resize and back makes it redraw at
        // once; the second pass covers a window that was still busy handling the show.
        void RepaintPhoenix(int index) {
            if(index<0 || index>=clients.Count || index==1 || profiles[index]==null || !profiles[index].Phoenix || clients[index]==null) return;
            NudgeSize(new IntPtr(clients[index].Handle));
            long handle=clients[index].Handle;
            var again=new System.Windows.Forms.Timer {Interval=400};
            again.Tick+=(s,e)=>{again.Stop();again.Dispose();if(!closing && index<clients.Count && clients[index]!=null && clients[index].Handle==handle && index==selected)NudgeSize(new IntPtr(handle));};
            again.Start();
        }
        static void NudgeSize(IntPtr h) {
            Native.Rect r;
            if(!Native.IsWindowVisible(h) || !Native.GetWindowRect(h,out r) || r.Bottom-r.Top<2) return;
            const uint flags=0x0216; // SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER
            Native.SetWindowPos(h,IntPtr.Zero,0,0,r.Right-r.Left,r.Bottom-r.Top-1,flags);
            Native.SetWindowPos(h,IntPtr.Zero,0,0,r.Right-r.Left,r.Bottom-r.Top,flags);
        }
        public static bool ShouldTransferFocus(IntPtr foreground,IntPtr host,IntPtr headerHandle,IntPtr selectedClient,IEnumerable<IntPtr> clientWindows,bool explicitSwitch) {
            if(!explicitSwitch || foreground==IntPtr.Zero || foreground==selectedClient) return false;
            if(foreground==host || foreground==headerHandle) return true;
            return clientWindows.Contains(foreground);
        }
        void FocusClient(bool explicitSwitch) {
            if(closing || editingLabel || movingWindow || clients[selected]==null || WindowState==FormWindowState.Minimized || AnyMenuVisible()) return;
            var target=new IntPtr(clients[selected].Handle);
            // Never refocus an already-active native client: doing so can send
            // keyboard focus back to its top-level window and blur its editor.
            // Owned popups and unrelated apps must retain their own focus too.
            var foreground=Native.GetForegroundWindow();
            if(!ShouldTransferFocus(foreground,Handle,header.Handle,target,clients.Where(c=>c!=null).Select(c=>new IntPtr(c.Handle)),explicitSwitch)) return;
            if(!IsEmbeddedClient(target)) { Native.SetForegroundWindow(target); return; }
            if(foreground!=Handle) Native.SetForegroundWindow(Handle);
            int pid; uint thread=Native.GetWindowThreadProcessId(target,out pid), current=Native.GetCurrentThreadId();
            bool attached=thread!=current && Native.AttachThreadInput(current,thread,true);
            try { Native.SetFocus(target); }
            finally { if(attached) Native.AttachThreadInput(current,thread,false); }
        }
        void QueueClientInputReset() {
            if(closing || !IsHandleCreated || inputResetQueued) return;
            inputResetQueued=true;
            Native.PostMessage(Handle,0x8005,new IntPtr(selected),IntPtr.Zero);
        }
        protected virtual IntPtr GestureForegroundWindow() { return Native.GetForegroundWindow(); }
        void RestoreInputAfterWindowGesture(int index) {
            if(closing || editingLabel || movingWindow || draggingTab>=0 || index!=selected || WindowState==FormWindowState.Minimized || AnyMenuVisible()) return;
            if(IsNotesClient(index) || IsWebClient(index)) return;
            if(IsVaultClient(index)) {
                var active=GestureForegroundWindow();
                if(vault!=null && (active==Handle || active==header.Handle)) vault.FocusVault();
                return;
            }
            if(clients[index]==null) return;
            var target=new IntPtr(clients[index].Handle);
            if(!Native.IsWindow(target)) return;
            var foreground=GestureForegroundWindow();
            if(foreground!=target && !ShouldTransferFocus(foreground,Handle,header.Handle,target,clients.Where(c=>c!=null).Select(c=>new IntPtr(c.Handle)),true)) return;
            int pid; uint thread=Native.GetWindowThreadProcessId(target,out pid), current=Native.GetCurrentThreadId();
            bool attached=thread!=current && Native.AttachThreadInput(current,thread,true);
            try {
                // SetFocus(target) alone is a no-op when USER32 already lists
                // that HWND as focused. A real blur/focus pair also updates the
                // Chromium renderer, as switching clients away and back does.
                var previous=Native.GetFocus();
                if(!IsEmbeddedClient(target)) {
                    // Activate the native top-level client, then refresh focus
                    // within that same window. Focusing its owner in between
                    // would reactivate the host instead of the Discord editor.
                    Native.SetForegroundWindow(target);Native.SetActiveWindow(target);
                    Native.SetFocus(target);
                    if(previous==target || Native.GetAncestor(previous,1)==target)Native.SetFocus(previous);
                    return;
                }
                Native.SetFocus(Handle);
                Native.SetFocus(previous==target || Native.GetAncestor(previous,1)==target?previous:target);
            } finally { if(attached) Native.AttachThreadInput(current,thread,false); }
        }
        // Mailspring is built with a native caption. With that caption removed, Chromium leaves the child window
        // it draws into up and to the left of the one that takes the mouse, so every click lands beside what
        // is shown. Put the drawing surface back on the client corner whenever it has strayed.
        static void AlignSurface(IntPtr client) {
            var surface=Native.FindWindowEx(client,IntPtr.Zero,"Intermediate D3D Window",null);
            Native.Rect at; var corner=new Native.Point();
            if(surface==IntPtr.Zero || !Native.GetWindowRect(surface,out at) || !Native.ClientToScreen(client,ref corner)) return;
            if(at.Left!=corner.X || at.Top!=corner.Y) Native.SetWindowPos(surface,IntPtr.Zero,0,0,0,0,0x0015);
        }
        void Fit() {
            if(!IsClientClosed(selected) && clients[selected]!=null && WindowState!=FormWindowState.Minimized) FitClient(selected,false);
            SyncHeader();
        }
        void FitClient(int index,bool frameChanged) {
            var saved=clients[index];
            if(saved==null || viewport.ClientSize.Width<1 || viewport.ClientSize.Height<1) return;
            var origin=viewport.PointToScreen(Point.Empty);
            var h=new IntPtr(saved.Handle);
            bool discord=index!=1 && !IsBlueDialClient(index);
            long currentStyle=Native.GetStyle(h,-16).ToInt64();
            if(discord && (currentStyle&0x01000000L)!=0) {
                Native.ShowWindow(h,4);
                Native.SetStyle(h,-16,new IntPtr(Native.GetStyle(h,-16).ToInt64()&~0x01000000L));
                frameChanged=true;
            }
            // Keep Electron as an owned top-level window. Cross-process
            // SetParent breaks Chromium's compositor across dock restarts.
            // A native region clips the unchanged desktop client to the viewport.
            // A legacy calibration must never expose Discord's native caption
            // beneath the shared tabs (including its second close button).
            int titleDip=discord?Math.Max(saved.NativeTitleDip,profiles[index].ContentTitleBarHeightDip):saved.NativeTitleDip;
            int nativeTitle=(int)Math.Round(titleDip*Native.GetDpiForWindow(h)/96f);
            // The title height is inside the native client area. Include the
            // remaining top frame inset, just as we include the side insets.
            int contentHeight=viewport.ClientSize.Height+nativeTitle;
            Native.Rect outer,client;
            if(frameChanged) {
                Native.SetWindowPos(h,IntPtr.Zero,origin.X,origin.Y,viewport.ClientSize.Width,contentHeight,0x0034);
                var clientOrigin=new Native.Point();
                if(Native.GetWindowRect(h,out outer) && Native.GetClientRect(h,out client) && Native.ClientToScreen(h,ref clientOrigin)) {
                    int limit=S(20);
                    saved.DockLeft=Math.Max(0,Math.Min(limit,clientOrigin.X-outer.Left));
                    saved.DockTop=Math.Max(0,Math.Min(limit,clientOrigin.Y-outer.Top));
                    saved.DockRight=Math.Max(0,Math.Min(limit,outer.Right-clientOrigin.X-client.Right));
                    saved.DockBottom=Math.Max(0,Math.Min(limit,outer.Bottom-clientOrigin.Y-client.Bottom));
                }
            }
            // Phoenix (GPUI) keeps a Windows caption style and can put its frame back after the dock
            // removes it (on a DPI or theme change), so measure the frame it has now on every fit
            // and keep any caption above the clip.
            if(discord && profiles[index].Phoenix) {
                var clientOrigin=new Native.Point();
                if(Native.GetWindowRect(h,out outer) && Native.GetClientRect(h,out client) && Native.ClientToScreen(h,ref clientOrigin) && client.Right>0 && client.Bottom>0) {
                    int side=S(20), top=S(72);
                    saved.DockLeft=Math.Max(0,Math.Min(side,clientOrigin.X-outer.Left));
                    saved.DockTop=Math.Max(0,Math.Min(top,clientOrigin.Y-outer.Top));
                    saved.DockRight=Math.Max(0,Math.Min(side,outer.Right-clientOrigin.X-client.Right));
                    saved.DockBottom=Math.Max(0,Math.Min(side,outer.Bottom-clientOrigin.Y-client.Bottom));
                }
            }
            // Compensate only for measured native frame insets. Extra overscan
            // crops real Discord content and enlarges its compositor surface.
            nativeTitle+=saved.DockTop;
            origin.Y-=nativeTitle;
            contentHeight=viewport.ClientSize.Height+nativeTitle;
            var target=new Rectangle(origin.X-saved.DockLeft,origin.Y,
                viewport.Width+saved.DockLeft+saved.DockRight,
                // Only the measured bottom frame. Adding it a second time pushed
                // Discord's bottom row (user panel, message box) under the clip.
                contentHeight+saved.DockBottom);
            // The region does not stop an Electron window from painting its side insets, which would spill
            // onto the next monitor or the window beside the dock (the Stream Wall). Keep the window inside
            // the dock; the inset then falls inside the viewport, where an EdgeCover hides it.
            var monitor=Rectangle.Intersect(Bounds,Screen.FromRectangle(Bounds).Bounds); // by bounds: asking by handle would create the window early
            int cutLeft=Math.Max(0,Math.Min(saved.DockLeft,monitor.Left-target.Left));
            int cutRight=Math.Max(0,Math.Min(saved.DockRight,target.Right-monitor.Right));
            // The same holds below: Chromium's compositor ignores the region there too, so a bottom inset
            // hanging past the dock painted a grey band over the panel underneath (NewsMap) whenever the app
            // was focused and raised above it.
            int cutBottom=Math.Max(0,Math.Min(saved.DockBottom,target.Bottom-monitor.Bottom));
            target=Rectangle.FromLTRB(target.Left+cutLeft,target.Top,target.Right-cutRight,target.Bottom-cutBottom);
            if(index==selected) {
                int top=origin.Y+nativeTitle, bottom=top+viewport.ClientSize.Height;
                leftStrip=cutLeft>0?Rectangle.FromLTRB(target.Left,top,target.Left+cutLeft,bottom):Rectangle.Empty;
                rightStrip=cutRight>0?Rectangle.FromLTRB(target.Right-cutRight,top,target.Right,bottom):Rectangle.Empty;
                bottomStrip=cutBottom>0?Rectangle.FromLTRB(target.Left,target.Bottom-cutBottom,target.Right,target.Bottom):Rectangle.Empty;
                // T3 Code draws Windows' caption buttons itself (Electron's title bar overlay, 46 x 40 DIP each); docked, it
                // loses minimize and maximize but keeps its close button, a second X under the dock's own. Cover it.
                if(IsT3Client(index)) { float dpi=Native.GetDpiForWindow(h)/96f; int right=target.Right-saved.DockRight; cornerStrip=Rectangle.FromLTRB(right-(int)Math.Round(46*dpi),top,right,top+(int)Math.Round(40*dpi)); }
                else cornerStrip=Rectangle.Empty;
                stripsFor=index;
            }
            bool moved=!Native.GetWindowRect(h,out outer) || outer.Left!=target.X || outer.Top!=target.Y || outer.Right-outer.Left!=target.Width || outer.Bottom-outer.Top!=target.Height;
            if(moved) Native.SetWindowPos(h,IntPtr.Zero,target.X,target.Y,target.Width,target.Height,0x0014);
            if(moved || frameChanged) {
                int clipLeft=saved.DockLeft-cutLeft;
                var region=Native.CreateRectRgn(clipLeft,nativeTitle,clipLeft+viewport.Width,contentHeight);
                if(Native.SetWindowRgn(h,region,true)==0) Native.DeleteObject(region);
            }

        }
        void UpdateChrome() {
            bool labelsChanged=false;
            for(int i=0;i<tabs.Count;i++) {
                string label=ClientLabel(i), shortLabel=TabLabel(i);
                if(tabs[i].Text!=shortLabel) { tabs[i].Text=shortLabel; labelsChanged=true; }
                if(tabs[i].AccessibleName!=label) tabs[i].AccessibleName=label;
                bool wasSelected=tabs[i].Selected; tabs[i].Selected=i==selected;
                tabs[i].Accent=i==1||profiles[i]==null?Color.Empty:AccountAccent(profiles[i]);tabs[i].Pinned=i!=1&&profiles[i]!=null&&profiles[i].Pinned;tabs[i].Invalidate();
                string tip=label+(!IsDiscordClient(i)?"  |  Middle-click to close":"  |  Right-click to rename or close");
                if(tips.GetToolTip(tabs[i])!=tip) tips.SetToolTip(tabs[i],tip);
                if(wasSelected!=tabs[i].Selected || labelsChanged) tabs[i].Invalidate();
            }
            renameItem.Visible=IsDiscordClient(selected) && !IsClientClosed(selected); reloadItem.Visible=browserItem.Visible=IsWebClient(selected) && !IsClientClosed(selected); closeTabItem.Visible=!IsClientClosed(selected);
            if(labelsChanged) LayoutChrome();
            string title=ClientLabel(selected)+" - Messenger Dock";
            if(Text!=title) Text=title;
            bool attached=clients[selected]!=null&&!IsClientClosed(selected), pending=deadlines[selected]>DateTime.Now;
            bool showVault=IsVaultClient(selected) && !IsClientClosed(selected);
            if(vault!=null) {vault.Visible=showVault;if(showVault)vault.BringToFront();}
            bool showNotes=IsNotesClient(selected) && !IsClientClosed(selected);
            if(notes!=null) {notes.Visible=showNotes;if(showNotes)notes.BringToFront();}
            foreach(var entry in webPanes) { bool show=entry.Key==selected && !IsClientClosed(selected); entry.Value.Visible=show; if(show) { entry.Value.BringToFront(); entry.Value.EnsureStarted(); } }
            showNotes|=IsWebClient(selected) && !IsClientClosed(selected);
            showVault|=showNotes; // both are drawn by the dock itself, with no desktop client to connect
            empty.Visible=false;UpdateRecovery(attached,pending,showVault);
            empty.Text=pending?"Connecting to "+names[selected]+"...":"Open "+names[selected]+" inside Messenger Dock\n\nRight-click the title bar and choose Connect to use your desktop client.";
            connectItem.Text="Connect "+names[selected]; connectItem.Enabled=!attached&&!pending; connectItem.Visible=!showVault && !attached && !IsClientClosed(selected);
            if(IsClientClosed(selected)) empty.Text="No clients open\n\nClick + to open a client.";
            bool signingIn=attached && System.Text.RegularExpressions.Regex.IsMatch(WindowCaption(new IntPtr(clients[selected].Handle)),"login|log in|authenticat",System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            status.Text=signingIn&&IsDiscordClient(selected)?"Waiting for sign-in in this account's Discord window":attached?names[selected]+" desktop client   /   Ctrl+Tab next   /   Ctrl+1-9 select tab":pending?"Waiting for "+names[selected]+" to open...":names[selected]+" is disconnected. Click Connect to try again.";
        }
        int themedClient=-1;
        void ApplyTheme() {
            int theme=0;
            if(themedClient==theme) return;
            themedClient=theme;
            // Shared NewsMap palette across Discord, Telegram, and the vault.
            Color surface=Chrome.Color(selected!=1?"#1b1a18":"#1b1a18");
            Color active=Chrome.Color(selected!=1?"#2a2926":"#2a2926");
            Color hover=Chrome.Color(selected!=1?"#22211e":"#22211e");
            BackColor=surface; bar.BackColor=surface; viewport.BackColor=surface;
            header.BackColor=surface; headerSlot.BackColor=BackColor;
            tabStrip.BackColor=surface;
            foreach(var tab in tabs) {
                tab.BackColor=surface; tab.ActiveSurface=active; tab.HoverSurface=hover;
                tab.InactiveText=Chrome.Color(selected!=1?"#b8b2a8":"#b8b2a8"); tab.Invalidate();
            }
            foreach(var button in new[]{minimize,maximize,close,addClient,tabOverflow,navigationBack,navigationForward}) { button.BackColor=surface; button.HoverSurface=hover; button.Invalidate(); }
            menu.BackColor=active; addMenu.BackColor=active; overflowMenu.BackColor=active; bar.Invalidate(); Invalidate();
        }
        void Shutdown() {
            if(closing) return; if(vault!=null)vault.LockVault(); closing=true; timer.Stop(); tabAnimation.Stop(); tabAnimation.Dispose();
            header.Close(); header.Dispose();
            var r=WindowState==FormWindowState.Normal?Bounds:RestoreBounds;
            try { SavePreferences(r); } catch(Exception ex) { Storage.Log(ex); }
            foreach(var c in clients) if(c!=null) { try { c.Restore(); } catch(Exception ex) { Storage.Log(ex); } }
            try { if(persistenceEnabled){Storage.Save("recovery.xml",new List<SavedClient>());var session=Storage.FilePath(recoveryFile);if(File.Exists(session))File.Delete(session);} } catch(Exception ex) { Storage.Log(ex); }
            if(keyboardHook!=IntPtr.Zero) { Native.UnhookWindowsHookEx(keyboardHook); keyboardHook=IntPtr.Zero; }
        }
        protected override void Dispose(bool disposing) {
            if(disposing){tabAnimation.Dispose();leftEdge.Dispose();rightEdge.Dispose();bottomEdge.Dispose();cornerEdge.Dispose();if(tray!=null){tray.Visible=false;if(tray.ContextMenuStrip!=null)tray.ContextMenuStrip.Dispose();tray.Dispose();}}
            base.Dispose(disposing);
        }
        [StructLayout(LayoutKind.Sequential)]
        struct MinMaxBounds {public Native.Point Reserved,MaxSize,MaxPosition,MinTrack,MaxTrack;}
        protected override void WndProc(ref Message m) {
            if(m.Msg==0x02E0 && m.LParam!=IntPtr.Zero) { // WM_DPICHANGED
                var suggested=(Native.Rect)Marshal.PtrToStructure(m.LParam,typeof(Native.Rect));
                base.WndProc(ref m);uiScale=(m.WParam.ToInt64()&0xffff)/96f;
                MinimumSize=new Size(S(640),S(420));
                var bounds=Rectangle.FromLTRB(suggested.Left,suggested.Top,suggested.Right,suggested.Bottom);
                Bounds=ConstrainToWorkArea(bounds,Screen.FromRectangle(bounds).WorkingArea);LayoutChrome();Fit();return;
            }
            if(m.Msg==0x0024 && m.LParam!=IntPtr.Zero) { // WM_GETMINMAXINFO
                base.WndProc(ref m);
                var limits=(MinMaxBounds)Marshal.PtrToStructure(m.LParam,typeof(MinMaxBounds));
                var monitor=Screen.FromHandle(Handle);var work=monitor.WorkingArea;
                limits.MaxPosition.X=work.Left-monitor.Bounds.Left;limits.MaxPosition.Y=work.Top-monitor.Bounds.Top;
                limits.MaxSize.X=work.Width;limits.MaxSize.Y=work.Height;
                limits.MaxTrack.X=work.Width;limits.MaxTrack.Y=work.Height;
                Marshal.StructureToPtr(limits,m.LParam,false);return;
            }
            // WM_ACTIVATEAPP distinguishes a return from another application
            // from routine owner/header notifications within the dock. Consume
            // it after native activation finishes, before click input begins.
            if(m.Msg==0x001C) activationInputPending=m.WParam!=IntPtr.Zero;
            if(m.Msg==0x0006 && (m.WParam.ToInt64()&0xffff)!=0 && activationInputPending) {
                activationInputPending=false;
                base.WndProc(ref m);
                RestoreInputAfterWindowGesture(selected);
                return;
            }
            // Resize/Snap styles are retained, but their classic non-client
            // painting can leave bright side edges after activation or resize.
            if(m.Msg==0x0085) { m.Result=IntPtr.Zero; return; } // WM_NCPAINT
            if(m.Msg==0x0086) { // WM_NCACTIVATE: update activation without painting a frame.
                m.LParam=new IntPtr(-1); base.WndProc(ref m); return;
            }
            if(m.Msg==0x0083) { m.Result=IntPtr.Zero; return; }
            if(m.Msg==0x0231) { movingWindow=true; }
            if(m.Msg==0x0232) { movingWindow=false; Fit(); QueueClientInputReset(); }
            if(m.Msg==0x8001) {
                int choice=m.WParam.ToInt32();
                int target=choice>=10&&choice<10+WebSites.All.Length?profiles.FindIndex(p=>p!=null&&p.Web==WebSites.All[choice-10].Id):choice==3?profiles.FindIndex(p=>p!=null&&p.BlueDial):
                    choice==2?profiles.FindIndex(p=>p!=null&&p.Mail):choice==4?profiles.FindIndex(p=>p!=null&&p.T3):choice==5?profiles.FindIndex(p=>p!=null&&p.Donut):choice==0?activeDiscord:1;
                if(target>=0){
                    if(choice==3&&(!Visible||WindowState==FormWindowState.Minimized))RestoreFromTray();
                    else if(choice==3)Native.SetForegroundWindow(Handle);
                    if(choice==2||choice==3||choice==4||choice==5||choice>=10)OpenClientTab(target);
                    else SelectClient(target);
                    if(choice==3)QueueClientInputReset();
                }
                m.Result=new IntPtr(1);return;
            }
            if(m.Msg==0x8003) { CloseClient(m.WParam.ToInt32()); m.Result=new IntPtr(1); return; }
            if(m.Msg==0x8004) { SelectTabShortcut(m.WParam.ToInt32()); m.Result=new IntPtr(1); return; }
            if(m.Msg==0x8008) { StepTab(m.WParam.ToInt32()>=0?-1:-2); m.Result=new IntPtr(1); return; }  // on (0) or back (-1) one open tab
            if(m.Msg==0x8005) { inputResetQueued=false; RestoreInputAfterWindowGesture(m.WParam.ToInt32()); m.Result=new IntPtr(1); return; }
            if(m.Msg==0x8007) { RestoreFromTray();m.Result=new IntPtr(1);return; }
            if(m.Msg==0x8002) { exitRequested=true;Close(); m.Result=new IntPtr(1); return; }
            if(m.Msg==0x0084 && WindowState!=FormWindowState.Maximized) {
                long xy=m.LParam.ToInt64(); var p=PointToClient(new System.Drawing.Point((short)(xy&0xffff),(short)((xy>>16)&0xffff)));
                int edge=S(6); bool left=p.X<edge,right=p.X>=ClientSize.Width-edge,top=p.Y<edge,bottom=p.Y>=ClientSize.Height-edge;
                int hit=top?(left?13:right?14:12):bottom?(left?16:right?17:15):left?10:right?11:0;
                if(hit!=0) { m.Result=new IntPtr(hit); return; }
            }
            base.WndProc(ref m);
        }
    }
    static class Program {
        static void Recover(string name="recovery.xml") { RecoveryFiles.Recover(name); }
        [STAThread] static void Main(string[] args) {
            Native.SetProcessDpiAwarenessContext(new IntPtr(-4));
            bool openPhone=args.Length==2 && args[0]=="--select" &&
                (args[1].Equals("phone",StringComparison.OrdinalIgnoreCase)||args[1].Equals("bluedial",StringComparison.OrdinalIgnoreCase));
            if(args.Length>0 && (args[0]=="--close" || args[0]=="--select" || args[0]=="--close-tab")) {
                bool delivered=false;
                Native.EnumWindows((h,d)=>{
                    int pid; Native.GetWindowThreadProcessId(h,out pid);
                    if(pid!=Process.GetCurrentProcess().Id && Native.GetStyle(h,-8)==IntPtr.Zero && (args[0]=="--close" || openPhone || Native.IsWindowVisible(h)) && (Native.GetStyle(h,-16).ToInt64()&0x000f0000)==0x000f0000 && String.Equals(Native.LaunchedExe(h),Application.ExecutablePath,StringComparison.OrdinalIgnoreCase)) {
                        int tabIndex;
                        if(args[0]=="--close-tab") { if(args.Length<2 || !Int32.TryParse(args[1],out tabIndex)) return false; Native.SendMessage(h,0x8003,new IntPtr(tabIndex),IntPtr.Zero); }
                        else Native.SendMessage(h,args[0]=="--close"?0x8002u:0x8001u,new IntPtr(openPhone?3:args.Length>1 && args[1].Equals("telegram",StringComparison.OrdinalIgnoreCase)?1:args.Length>1 && args[1].Equals("mail",StringComparison.OrdinalIgnoreCase)?2:args.Length>1 && args[1].Equals("t3",StringComparison.OrdinalIgnoreCase)?4:args.Length>1 && args[1].Equals("donut",StringComparison.OrdinalIgnoreCase)?5:args.Length>1 && WebSites.Find(args[1].ToLowerInvariant())!=null?10+Array.IndexOf(WebSites.All,WebSites.Find(args[1].ToLowerInvariant())):0),IntPtr.Zero);
                        delivered=true;return false;
                    } return true;
                },IntPtr.Zero);
                if(delivered||!openPhone)return;
            }
            if((args.Length==2||args.Length==3) && args[0]=="--watch") {
                try { using(var parent=Process.GetProcessById(Int32.Parse(args[1]))) parent.WaitForExit(); } catch {}
                try { Recover(args.Length==3?args[2]:"recovery.xml"); } catch(Exception ex) { Storage.Log(ex); } return;
            }
            bool first;
            using(var mutex=new Mutex(true,"Local\\Pepsi.MessengerDock",out first)) {
                if(!first) {
                    Native.EnumWindows((h,d)=>{int pid;Native.GetWindowThreadProcessId(h,out pid);if(pid!=Process.GetCurrentProcess().Id && Native.GetStyle(h,-8)==IntPtr.Zero && (Native.GetStyle(h,-16).ToInt64()&0x000f0000)==0x000f0000 && String.Equals(Native.LaunchedExe(h),Application.ExecutablePath,StringComparison.OrdinalIgnoreCase)){Native.PostMessage(h,0x8007,IntPtr.Zero,IntPtr.Zero);return false;}return true;},IntPtr.Zero);return;
                }
                if(args.Length==1 && args[0]=="--recover") { Recover(); return; }
                Recover(); Native.SetCurrentProcessExplicitAppUserModelID("Pepsi.MessengerDock");
                Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
                Application.ThreadException+=(s,e)=> { Storage.Log(e.Exception); MessageBox.Show(e.Exception.Message,"Messenger Dock"); };
                using(var form=new DockForm()) {
                    if(openPhone)form.Shown+=(s,e)=>Native.PostMessage(form.Handle,0x8001,new IntPtr(3),IntPtr.Zero);
                    Application.Run(form);
                }
            }
        }
    }
}
