using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace MessengerDock {
    // The owner's own spherein.space panels, shown as the real site (same page, same sign-in) in a tab.
    public sealed class WebSite {
        public string Id, Name, Url, Color, Letter;
        public string Host { get { return new Uri(Url).Host; } }
    }
    public static class WebSites {
        public static readonly WebSite[] All = {
            new WebSite {Id="noo",Name="Noosphere",Url="https://noo.spherein.space/",Color="#7fbf8f",Letter="N"},
            new WebSite {Id="orbi",Name="Orbisphere",Url="https://orbi.spherein.space/",Color="#56b6e8",Letter="O"},
            new WebSite {Id="vpn",Name="VPN",Url="https://vpn.spherein.space/",Color="#d9a657",Letter="V"},
            new WebSite {Id="relays",Name="Relays",Url="https://relays.spherein.space/",Color="#c58af9",Letter="R"},
        };
        public static WebSite Find(string id) { return All.FirstOrDefault(s=>s.Id==id); }
        static readonly Dictionary<string,Image> icons=new Dictionary<string,Image>();
        static string IconPath(string id) { return Storage.FilePath(Path.Combine("web-icons",id+".png")); }
        // Last favicon the site served, so the tab has its real icon before the page is first opened.
        public static Image Icon(string id) {
            Image image;
            if(icons.TryGetValue(id,out image)) return image;
            try { var path=IconPath(id); if(File.Exists(path)) using(var s=new MemoryStream(File.ReadAllBytes(path))) image=new Bitmap(Image.FromStream(s)); } catch(Exception ex) { Storage.Log(ex); }
            icons[id]=image; return image;
        }
        public static void SaveIcon(string id,byte[] png) {
            try {
                Directory.CreateDirectory(Path.Combine(Storage.Folder,"web-icons"));
                using(var s=new MemoryStream(png)) icons[id]=new Bitmap(Image.FromStream(s));
                File.WriteAllBytes(IconPath(id),png);
            } catch(Exception ex) { Storage.Log(ex); }
        }
        public static void DrawTile(Graphics g,WebSite site,RectangleF r,Color back) {
            var icon=Icon(site.Id);
            if(icon!=null) { g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic; g.DrawImage(icon,r); return; }
            using(var brush=new SolidBrush(Chrome.Color(site.Color))) using(var tile=Chrome.Round(r,r.Width*.2f)) g.FillPath(brush,tile);
            using(var mark=new Font("Segoe UI Variable Text",r.Height*.56f,FontStyle.Bold,GraphicsUnit.Pixel))
                TextRenderer.DrawText(g,site.Letter,mark,Rectangle.Round(r),back,TextFormatFlags.NoPadding|TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
        }
    }

    // WinForms hands focus on with Select(directed:true) when a tab switch hides the control that had it, and
    // WebView2 turns that into "Tab pressed": the page focuses its first link (the logo) and shows a focus ring.
    // The dock never tabs into a page, so focus always arrives as a plain programmatic focus.
    sealed class PageView : WebView2 {
        protected override void Select(bool directed,bool forward) { base.Select(false,forward); }
    }

    // One tab's page. Every pane shares one WebView2 environment (one browser and GPU process; one renderer
    // per site), and nothing starts until the tab is first opened. A hidden pane stops painting and asks the
    // engine to keep little memory, but the page keeps running so consoles and live views stay current.
    public sealed class WebPane : Panel {
        static Task<CoreWebView2Environment> environment;
        static Task<CoreWebView2Environment> SharedEnvironment() {
            if(environment==null) {
                var folder=Path.Combine(Storage.Folder,"WebView");
                var options=new CoreWebView2EnvironmentOptions("--disable-features=msSmartScreenProtection,msEdgeShoppingAssistant");
                environment=CoreWebView2Environment.CreateAsync(null,folder,options);
            }
            return environment;
        }
        public readonly WebSite Page;
        public event EventHandler IconChanged;
        WebView2 view; Label message; bool starting;
        public WebPane(WebSite site) {
            Page=site; Dock=DockStyle.Fill; BackColor=Chrome.Color("#1b1a18"); Visible=false;
            message=new Label {Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,ForeColor=Chrome.Color("#b8b2a8"),BackColor=BackColor,Text="Opening "+site.Name+"..."};
            Controls.Add(message);
        }
        public bool Started { get { return view!=null && view.CoreWebView2!=null; } }
        public async void Open() {
            if(view!=null) { if(Started) Wake(); view.Focus(); return; }
            if(starting) return; starting=true;
            try {
                view=new PageView {Dock=DockStyle.Fill,DefaultBackgroundColor=Chrome.Color("#1b1a18"),Visible=false};
                Controls.Add(view); view.BringToFront();
                await view.EnsureCoreWebView2Async(await SharedEnvironment());
                var core=view.CoreWebView2;
                core.Settings.IsStatusBarEnabled=false;
                core.Settings.IsGeneralAutofillEnabled=false;
                core.Settings.IsPasswordAutosaveEnabled=false;
                core.NewWindowRequested+=(s,e)=>{
                    // Sign-in (GitHub, auth.spherein.space) and the site's own links stay in the tab; anything else
                    // goes to the default browser, as it would from a pinned browser app.
                    e.Handled=true;
                    Uri uri; if(!Uri.TryCreate(e.Uri,UriKind.Absolute,out uri)) return;
                    if(uri.Host.EndsWith("spherein.space",StringComparison.OrdinalIgnoreCase) || uri.Host.Equals("github.com",StringComparison.OrdinalIgnoreCase)) core.Navigate(e.Uri);
                    else if(uri.Scheme==Uri.UriSchemeHttps || uri.Scheme==Uri.UriSchemeHttp) try { Process.Start(new ProcessStartInfo(uri.AbsoluteUri){UseShellExecute=true}); } catch(Exception ex) { Storage.Log(ex); }
                };
                core.FaviconChanged+=async(s,e)=>{
                    try {
                        Uri uri; if(!Uri.TryCreate(core.Source,UriKind.Absolute,out uri) || !uri.Host.Equals(Page.Host,StringComparison.OrdinalIgnoreCase)) return;
                        using(var stream=await core.GetFaviconAsync(CoreWebView2FaviconImageFormat.Png)) {
                            if(stream==null) return;
                            using(var copy=new MemoryStream()) { stream.CopyTo(copy); if(copy.Length==0) return; WebSites.SaveIcon(Page.Id,copy.ToArray()); }
                        }
                        var handler=IconChanged; if(handler!=null) handler(this,EventArgs.Empty);
                    } catch(Exception ex) { Storage.Log(ex); }
                };
                core.NavigationCompleted+=(s,e)=>{ if(!view.Visible) { view.Visible=true; message.Visible=false; } };
                core.ProcessFailed+=(s,e)=>{ if(e.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited || e.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessUnresponsive) try { core.Reload(); } catch {} };
                core.Navigate(Page.Url);
                view.Focus();
            } catch(Exception ex) {
                Storage.Log(ex);
                message.Text=Page.Name+" could not open.\n\n"+ex.Message+"\n\nThe Microsoft Edge WebView2 Runtime is needed.";
                if(view!=null) { Controls.Remove(view); view.Dispose(); view=null; }
            } finally { starting=false; }
        }
        void Wake() { try { view.CoreWebView2.MemoryUsageTargetLevel=CoreWebView2MemoryUsageTargetLevel.Normal; } catch {} }
        // Called when another tab takes over. The WinForms control already tells the engine it is hidden
        // (no painting, timers throttled); this also lets it drop caches.
        public void Rest() { if(Started) try { view.CoreWebView2.MemoryUsageTargetLevel=CoreWebView2MemoryUsageTargetLevel.Low; } catch {} }
        public void EnsureStarted() { if(view==null && !starting) Open(); }
        // A closed tab gives its renderer back; reopening it loads the page again.
        public void Stop() {
            if(view==null || starting) return;
            Controls.Remove(view); view.Dispose(); view=null;
            message.Text="Opening "+Page.Name+"..."; message.Visible=true;
        }
        public void OpenInBrowser() {
            string url=Started?view.CoreWebView2.Source:Page.Url;
            try { Process.Start(new ProcessStartInfo(url){UseShellExecute=true}); } catch(Exception ex) { Storage.Log(ex); }
        }
        public void GoBack() { if(Started && view.CoreWebView2.CanGoBack) view.CoreWebView2.GoBack(); }
        public void GoForward() { if(Started && view.CoreWebView2.CanGoForward) view.CoreWebView2.GoForward(); }
        public void Reload() { if(Started) view.CoreWebView2.Reload(); else Open(); }
        public void Home() { if(Started) view.CoreWebView2.Navigate(Page.Url); else Open(); }
        protected override void Dispose(bool disposing) { if(disposing && view!=null) { view.Dispose(); view=null; } base.Dispose(disposing); }
    }
}
