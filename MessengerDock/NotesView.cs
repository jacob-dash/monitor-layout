using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace MessengerDock {
    // The sign-in puzzle NewsMap asks for: drag the piece sideways into its gap.
    sealed class NotesPuzzle : Control {
        public Image Scene, Piece;
        public int PieceX, PieceY, SceneWidth=300, PieceSize=48;
        int grab;
        public NotesPuzzle() {
            SetStyle(ControlStyles.OptimizedDoubleBuffer|ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.Selectable,true);
            Cursor=Cursors.Hand; TabStop=true; AccessibleName="Sign-in puzzle. Drag the piece into its gap, or use the left and right arrow keys.";
        }
        float K { get { return Width/(float)SceneWidth; } }
        void Place(int x) { PieceX=Math.Max(0,Math.Min(SceneWidth-PieceSize,x)); Invalidate(); }
        protected override bool IsInputKey(Keys key) { return key==Keys.Left || key==Keys.Right || base.IsInputKey(key); }
        protected override void OnKeyDown(KeyEventArgs e) {
            if(e.KeyCode==Keys.Left) Place(PieceX-1); else if(e.KeyCode==Keys.Right) Place(PieceX+1);
            base.OnKeyDown(e);
        }
        protected override void OnMouseDown(MouseEventArgs e) {
            Focus(); grab=(int)(e.X/K)-PieceX;
            if(grab<0 || grab>PieceSize) { grab=PieceSize/2; Place((int)Math.Round(e.X/K)-grab); }
            base.OnMouseDown(e);
        }
        protected override void OnMouseMove(MouseEventArgs e) {
            if(e.Button==MouseButtons.Left) Place((int)Math.Round(e.X/K)-grab);
            base.OnMouseMove(e);
        }
        protected override void OnPaint(PaintEventArgs e) {
            var g=e.Graphics; g.Clear(Chrome.Color("#22211e"));
            if(Scene==null || Piece==null) {
                TextRenderer.DrawText(g,"Loading puzzle...",Font,ClientRectangle,Chrome.Color("#b8b2a8"),TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
                return;
            }
            g.InterpolationMode=InterpolationMode.HighQualityBicubic;
            g.DrawImage(Scene,0,0,Width,Height);
            g.DrawImage(Piece,PieceX*K,PieceY*K,PieceSize*K,PieceSize*K);
            // The piece is cut from the same picture, so frame it to keep it findable.
            using(var pen=new Pen(Chrome.Color("#d97757"))) g.DrawRectangle(pen,PieceX*K,PieceY*K,PieceSize*K-1,PieceSize*K-1);
        }
    }
    // Read-only view of the notes held by a running NewsMap. Everything comes
    // from NewsMap's own HTTP API; its data files are never opened here.
    public sealed class NotesControl : UserControl {
        sealed class Note { public string Id="", Title="", Body="", Updated=""; public bool Pinned; }
        sealed class Reply { public int Status; public string Body="", Cookie; }
        enum Kind { Notes, SignIn, Offline, Problem }
        sealed class Outcome { public Kind Kind; public List<Note> Notes; public string Message; }
        const string SessionFile="newsmap-session.bin";
        readonly string baseUrl, host; readonly bool persist; readonly float scale;
        readonly Color surface=Chrome.Color("#1b1a18"), card=Chrome.Color("#22211e"), text=Chrome.Color("#ece8e1"), muted=Chrome.Color("#b8b2a8");
        readonly Label status=new Label(), readerTitle=new Label(), readerMeta=new Label(), gateTitle=new Label(), gateDetail=new Label(), gateError=new Label(), hint=new Label();
        readonly ListBox list=new ListBox();
        readonly TextBox body=new TextBox(), password=new TextBox();
        readonly Panel content=new Panel(), gate=new Panel();
        readonly FlowLayoutPanel form=new FlowLayoutPanel();
        readonly NotesPuzzle puzzle=new NotesPuzzle();
        readonly Button refresh, signIn, retry;
        readonly Font titleFont, smallFont;
        string cookie, captchaId; bool busy, signingIn;

        public NotesControl(string url,string hostHeader,bool persistSession,float uiScale) {
            baseUrl=(String.IsNullOrWhiteSpace(url)?"http://127.0.0.1:3001":url.Trim()).TrimEnd('/');
            host=(hostHeader ?? "").Trim(); persist=persistSession; scale=uiScale;
            Dock=DockStyle.Fill; BackColor=surface; ForeColor=text; Font=new Font("Segoe UI Variable Text",10);
            titleFont=new Font("Segoe UI Variable Text",10,FontStyle.Bold); smallFont=new Font("Segoe UI Variable Text",8.5f);
            if(persist) cookie=ReadSession();

            var top=new Panel {Dock=DockStyle.Top,Height=S(46),BackColor=surface,Padding=new Padding(S(16),S(8),S(12),S(8))};
            var heading=new Label {Text="Notes",Dock=DockStyle.Left,Width=S(70),TextAlign=ContentAlignment.MiddleLeft,Font=new Font("Segoe UI Variable Text",11,FontStyle.Bold),ForeColor=text};
            status.Dock=DockStyle.Fill; status.TextAlign=ContentAlignment.MiddleLeft; status.ForeColor=muted; status.AutoEllipsis=true;
            refresh=MakeButton("Refresh",false); refresh.Dock=DockStyle.Right; refresh.Click+=(s,e)=>Reload();
            top.Controls.Add(status); top.Controls.Add(heading); top.Controls.Add(refresh);

            list.Dock=DockStyle.Left; list.Width=S(290); list.BorderStyle=BorderStyle.None; list.BackColor=card; list.ForeColor=text;
            list.DrawMode=DrawMode.OwnerDrawFixed; list.ItemHeight=S(52); list.IntegralHeight=false; list.AccessibleName="Notes";
            list.DrawItem+=DrawNote; list.SelectedIndexChanged+=(s,e)=>ShowNote();
            var reader=new Panel {Dock=DockStyle.Fill,BackColor=surface,Padding=new Padding(S(22),S(14),S(8),S(8))};
            readerTitle.Dock=DockStyle.Top; readerTitle.Height=S(34); readerTitle.AutoEllipsis=true; readerTitle.UseMnemonic=false; readerTitle.Font=new Font("Segoe UI Variable Text",14,FontStyle.Bold); readerTitle.ForeColor=text;
            readerMeta.Dock=DockStyle.Top; readerMeta.Height=S(26); readerMeta.ForeColor=muted; readerMeta.Font=smallFont;
            body.Dock=DockStyle.Fill; body.Multiline=true; body.ReadOnly=true; body.ScrollBars=ScrollBars.Vertical; body.BorderStyle=BorderStyle.None;
            body.BackColor=surface; body.ForeColor=text; body.Font=new Font("Segoe UI Variable Text",10.5f); body.AccessibleName="Note text";
            reader.Controls.Add(body); reader.Controls.Add(readerMeta); reader.Controls.Add(readerTitle);
            content.Dock=DockStyle.Fill; content.BackColor=surface; content.Controls.Add(reader); content.Controls.Add(list);

            gate.Dock=DockStyle.Fill; gate.BackColor=surface; gate.Visible=false;
            form.FlowDirection=FlowDirection.TopDown; form.WrapContents=false; form.AutoSize=true; form.AutoSizeMode=AutoSizeMode.GrowAndShrink; form.BackColor=surface;
            int width=S(300);
            gateTitle.AutoSize=true; gateTitle.MaximumSize=new Size(width,0); gateTitle.Font=new Font("Segoe UI Variable Text",13,FontStyle.Bold); gateTitle.ForeColor=text; gateTitle.Margin=new Padding(0,0,0,S(6));
            gateDetail.AutoSize=true; gateDetail.MaximumSize=new Size(width,0); gateDetail.ForeColor=muted; gateDetail.Margin=new Padding(0,0,0,S(14));
            var passwordLabel=new Label {Text="NewsMap password",AutoSize=true,ForeColor=muted,Font=smallFont,Margin=new Padding(0,0,0,S(4))};
            password.Width=width; password.UseSystemPasswordChar=true; password.BackColor=card; password.ForeColor=text; password.BorderStyle=BorderStyle.FixedSingle; password.AccessibleName="NewsMap password"; password.Margin=new Padding(0,0,0,S(10));
            password.KeyDown+=(s,e)=>{ if(e.KeyCode==Keys.Enter) { e.SuppressKeyPress=true; SignIn(); } };
            puzzle.Size=new Size(width,width/2); puzzle.Font=smallFont; puzzle.Margin=new Padding(0,0,0,S(4));
            hint.AutoSize=true; hint.MaximumSize=new Size(width,0); hint.ForeColor=muted; hint.Font=smallFont; hint.Text="Drag the framed piece into its gap (arrow keys nudge it)."; hint.Margin=new Padding(0,0,0,S(12));
            signIn=MakeButton("Sign in",true); signIn.Width=width; signIn.Click+=(s,e)=>SignIn();
            retry=MakeButton("Retry",true); retry.Width=width; retry.Click+=(s,e)=>Reload();
            gateError.AutoSize=true; gateError.MaximumSize=new Size(width,0); gateError.ForeColor=Chrome.Color("#e06c6c"); gateError.Margin=new Padding(0,S(10),0,0);
            form.Controls.AddRange(new Control[]{gateTitle,gateDetail,passwordLabel,password,puzzle,hint,signIn,retry,gateError});
            gate.Controls.Add(form);
            gate.Resize+=(s,e)=>CenterForm(); form.SizeChanged+=(s,e)=>CenterForm();

            Controls.Add(content); Controls.Add(gate); Controls.Add(top);
            status.Text="Open this tab to load your NewsMap notes.";
        }
        int S(float value) { return (int)Math.Round(value*scale); }
        void CenterForm() { form.Location=new Point(Math.Max(0,(gate.ClientSize.Width-form.Width)/2),Math.Max(S(16),(gate.ClientSize.Height-form.Height)/2)); }
        Button MakeButton(string label,bool primary) {
            var button=new Button {Text=label,FlatStyle=FlatStyle.Flat,Height=S(30),Width=S(92),Cursor=Cursors.Hand,UseMnemonic=false,
                BackColor=primary?Chrome.Color("#d97757"):card,ForeColor=primary?Color.White:text,Margin=new Padding(0,0,0,S(6))};
            button.FlatAppearance.BorderColor=primary?Chrome.Color("#d97757"):Chrome.Color("#33312d");
            return button;
        }

        // Called when the tab is selected. A sign-in in progress is left alone.
        public void Open() {
            if(gate.Visible && password.Visible) password.Focus(); else { list.Focus(); Reload(); }
        }
        public async void Reload() {
            if(busy || IsDisposed) return;
            busy=true; refresh.Enabled=false; retry.Enabled=false; status.Text="Loading notes from NewsMap...";
            Outcome outcome;
            try { outcome=await Task.Run(()=>Fetch()); }
            catch(Exception e) { Storage.Log(e); outcome=new Outcome {Kind=Kind.Problem,Message="NewsMap answered in a way the dock did not understand."}; }
            busy=false; if(IsDisposed) return;
            refresh.Enabled=true; retry.Enabled=true;
            if(outcome.Kind==Kind.Notes) ShowNotes(outcome.Notes);
            else if(outcome.Kind==Kind.SignIn) ShowSignIn();
            else if(outcome.Kind==Kind.Offline) ShowMessage("NewsMap is not running","Start NewsMap, then click Retry. Notes are read from NewsMap at "+baseUrl+" while it is running.","NewsMap is not running.");
            else ShowMessage("Notes could not be loaded",outcome.Message,"Notes could not be loaded.");
        }
        Outcome Fetch() {
            Reply reply;
            try { reply=Send("GET","/api/notes",null); }
            catch(WebException) { return new Outcome {Kind=Kind.Offline}; }
            catch(IOException) { return new Outcome {Kind=Kind.Offline}; }
            if(reply.Status==401) return new Outcome {Kind=Kind.SignIn};
            var json=Parse(reply.Body);
            if(reply.Status==200 && json!=null && json.ContainsKey("notes")) {
                var notes=new List<Note>();
                var items=json["notes"] as IEnumerable;
                if(items!=null) foreach(var item in items) {
                    var fields=item as Dictionary<string,object>; if(fields==null) continue;
                    notes.Add(new Note {Id=Field(fields,"id"),Title=Field(fields,"title"),Body=Field(fields,"body"),Updated=Field(fields,"updatedAt"),Pinned=fields.ContainsKey("pinned") && fields["pinned"] is bool && (bool)fields["pinned"]});
                }
                // Newest edit first. ISO timestamps from NewsMap sort as text.
                return new Outcome {Kind=Kind.Notes,Notes=notes.OrderByDescending(n=>n.Updated,StringComparer.Ordinal).ToList()};
            }
            string error=json==null?"":Field(json,"error");
            if(reply.Status==403 && error=="Unrecognized host") return new Outcome {Kind=Kind.Problem,Message="NewsMap refused the address \""+host+"\". Set NotesHost in the dock's preferences.xml to the host and port of NewsMap's PUBLIC_URL."};
            if(json==null) return new Outcome {Kind=Kind.Problem,Message="Something other than NewsMap answered at "+baseUrl+". Set NotesUrl in the dock's preferences.xml to NewsMap's own address."};
            return new Outcome {Kind=Kind.Problem,Message=error.Length>0?"NewsMap said: "+error:"NewsMap answered with status "+reply.Status+"."};
        }
        void ShowNotes(List<Note> notes) {
            var current=list.SelectedItem as Note; string keep=current==null?null:current.Id;
            gate.Visible=false; content.Visible=true;
            list.BeginUpdate(); list.Items.Clear(); foreach(var note in notes) list.Items.Add(note); list.EndUpdate();
            int index=keep==null?-1:notes.FindIndex(n=>n.Id==keep);
            if(notes.Count>0) list.SelectedIndex=index<0?0:index;
            ShowNote();
            status.Text=(notes.Count==1?"1 note":notes.Count+" notes")+", newest first  |  updated "+DateTime.Now.ToShortTimeString();
        }
        void ShowNote() {
            var note=list.SelectedItem as Note;
            if(note==null) { readerTitle.Text="No notes yet"; readerMeta.Text=""; body.Text="Write a note in NewsMap, then click Refresh."; return; }
            readerTitle.Text=Title(note); readerMeta.Text=(note.Pinned?"Pinned  |  ":"")+"Edited "+When(note);
            body.Text=note.Body.Replace("\r\n","\n").Replace("\n","\r\n"); body.SelectionStart=0; body.SelectionLength=0;
        }
        static string Title(Note note) { return note.Title.Trim().Length>0?note.Title.Trim():"Untitled"; }
        static string When(Note note) {
            DateTime when;
            return DateTime.TryParse(note.Updated,null,System.Globalization.DateTimeStyles.RoundtripKind,out when)?when.ToLocalTime().ToString("g"):note.Updated;
        }
        void DrawNote(object sender,DrawItemEventArgs e) {
            if(e.Index<0) return;
            var note=(Note)list.Items[e.Index]; var r=e.Bounds; int pad=S(14);
            var flags=TextFormatFlags.Left|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding|TextFormatFlags.EndEllipsis|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix;
            using(var brush=new SolidBrush((e.State&DrawItemState.Selected)!=0?Chrome.Color("#493129"):card)) e.Graphics.FillRectangle(brush,r);
            TextRenderer.DrawText(e.Graphics,Title(note),titleFont,new Rectangle(r.X+pad,r.Y+S(7),r.Width-pad*2,S(20)),text,flags);
            TextRenderer.DrawText(e.Graphics,(note.Pinned?"Pinned  |  ":"")+When(note),smallFont,new Rectangle(r.X+pad,r.Y+S(28),r.Width-pad*2,S(18)),muted,flags);
        }

        void ShowGate(string title,string detail,bool login) {
            gateTitle.Text=title; gateDetail.Text=detail; gateError.Text="";
            form.Controls[2].Visible=password.Visible=puzzle.Visible=hint.Visible=signIn.Visible=login; retry.Visible=!login;
            content.Visible=false; gate.Visible=true; gate.BringToFront(); CenterForm();
        }
        void ShowMessage(string title,string detail,string summary) { list.Items.Clear(); ShowGate(title,detail,false); status.Text=summary; }
        void ShowSignIn() {
            // A saved session NewsMap no longer accepts is of no further use.
            if(cookie!=null) { cookie=null; ForgetSession(); }
            list.Items.Clear();
            ShowGate("Sign in to NewsMap","NewsMap keeps notes private, so it needs your NewsMap password. The dock keeps the resulting session, never the password.",true);
            status.Text="Sign in to read your notes."; password.Focus(); NewPuzzle();
        }
        async void NewPuzzle() {
            captchaId=null; puzzle.Scene=null; puzzle.Piece=null; puzzle.PieceX=0; puzzle.Invalidate();
            try {
                var reply=await Task.Run(()=>Send("GET","/api/captcha",null));
                if(IsDisposed) return;
                var json=Parse(reply.Body);
                if(reply.Status!=200 || json==null) { gateError.Text=json!=null && Field(json,"error").Length>0?Field(json,"error"):"NewsMap did not provide a sign-in puzzle. Click the Notes tab to try again."; return; }
                puzzle.Scene=Picture(Field(json,"image")); puzzle.Piece=Picture(Field(json,"piece"));
                puzzle.SceneWidth=Number(json,"w",300); puzzle.PieceSize=Number(json,"size",48); puzzle.PieceY=Number(json,"y",0);
                int height=Number(json,"h",150); puzzle.Height=puzzle.Width*height/Math.Max(1,puzzle.SceneWidth);
                captchaId=Field(json,"id"); puzzle.Invalidate();
            } catch(Exception e) { if(!(e is WebException)) Storage.Log(e); if(!IsDisposed) gateError.Text="NewsMap stopped answering. Check that it is running, then click the Notes tab again."; }
        }
        async void SignIn() {
            if(signingIn || captchaId==null || password.Text.Length==0) { if(password.Text.Length==0) gateError.Text="Enter your NewsMap password."; return; }
            signingIn=true; signIn.Enabled=false; gateError.Text="";
            string json=new JavaScriptSerializer().Serialize(new Dictionary<string,object>{{"password",password.Text},{"captchaId",captchaId},{"captchaAnswer",puzzle.PieceX}});
            Reply reply=null;
            try { reply=await Task.Run(()=>Send("POST","/api/login",json)); } catch(Exception e) { if(!(e is WebException)) Storage.Log(e); }
            signingIn=false; if(IsDisposed) return; signIn.Enabled=true;
            if(reply==null) { gateError.Text="NewsMap stopped answering. Check that it is running."; return; }
            var match=Regex.Match(reply.Cookie ?? "","nm_auth=([^;,\\s]+)");
            if(reply.Status==200 && match.Success) {
                cookie=match.Groups[1].Value; password.Text="";
                if(persist) SaveSession(cookie);
                Reload(); return;
            }
            var answer=Parse(reply.Body); string error=answer==null?"":Field(answer,"error");
            gateError.Text=error.Length>0?error:"Sign-in failed (status "+reply.Status+").";
            NewPuzzle(); // each puzzle is single use
        }

        Reply Send(string method,string path,string json) {
            var request=(HttpWebRequest)WebRequest.Create(baseUrl+path);
            request.Method=method; request.Proxy=null; request.Timeout=6000; request.ReadWriteTimeout=15000; request.AllowAutoRedirect=false;
            request.Accept="application/json"; request.UserAgent="MessengerDock";
            // NewsMap only answers requests addressed to its public host name.
            if(host.Length>0) request.Host=host;
            if(!String.IsNullOrEmpty(cookie)) request.Headers["Cookie"]="nm_auth="+cookie;
            // On this PC NewsMap's notes also need its per-boot key (server/local-key.js), kept in its data folder.
            string localKey=LocalKey(); if(localKey.Length>0) request.Headers["X-NewsMap-Local"]=localKey;
            if(json!=null) {
                var bytes=Encoding.UTF8.GetBytes(json); request.ContentType="application/json"; request.ContentLength=bytes.Length;
                using(var stream=request.GetRequestStream()) stream.Write(bytes,0,bytes.Length);
            }
            HttpWebResponse response;
            try { response=(HttpWebResponse)request.GetResponse(); }
            catch(WebException e) { response=e.Response as HttpWebResponse; if(response==null) throw; }
            using(response) using(var reader=new StreamReader(response.GetResponseStream(),Encoding.UTF8))
                return new Reply {Status=(int)response.StatusCode,Body=reader.ReadToEnd(),Cookie=response.Headers["Set-Cookie"]};
        }
        // "<boot minute> <key>" in NewsMap's data\local-session.key; NEWSMAP_LOCAL_KEY_FILE names another file.
        static string LocalKey() {
            try {
                string file=Environment.GetEnvironmentVariable("NEWSMAP_LOCAL_KEY_FILE");
                if(String.IsNullOrWhiteSpace(file)) file=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),"Desktop","Infrastructure","NewsMap","data","local-session.key");
                string[] parts=File.ReadAllText(file).Trim().Split((char[])null,StringSplitOptions.RemoveEmptyEntries);
                string key=parts.Length>1?parts[1]:"";
                return Regex.IsMatch(key,"^[a-f0-9]{64}$")?key:"";
            } catch { return ""; }
        }
        static Dictionary<string,object> Parse(string value) {
            try { return new JavaScriptSerializer {MaxJsonLength=Int32.MaxValue}.DeserializeObject(value) as Dictionary<string,object>; }
            catch { return null; }
        }
        static string Field(Dictionary<string,object> fields,string key) { object value; return fields.TryGetValue(key,out value) && value is string?(string)value:""; }
        static int Number(Dictionary<string,object> fields,string key,int fallback) {
            object value; if(!fields.TryGetValue(key,out value) || value==null) return fallback;
            try { return Convert.ToInt32(value); } catch { return fallback; }
        }
        static Image Picture(string dataUrl) {
            int comma=dataUrl.IndexOf(','); if(comma<0) return null;
            // The bitmap keeps reading its stream, so the stream is left open.
            try { return Image.FromStream(new MemoryStream(Convert.FromBase64String(dataUrl.Substring(comma+1)))); } catch { return null; }
        }
        // The session is kept encrypted for this Windows account only.
        static string ReadSession() {
            try { return Encoding.UTF8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(Storage.FilePath(SessionFile)),null,DataProtectionScope.CurrentUser)); }
            catch { return null; }
        }
        static void SaveSession(string value) {
            try { File.WriteAllBytes(Storage.FilePath(SessionFile),ProtectedData.Protect(Encoding.UTF8.GetBytes(value),null,DataProtectionScope.CurrentUser)); }
            catch(Exception e) { Storage.Log(e); }
        }
        void ForgetSession() { if(!persist) return; try { File.Delete(Storage.FilePath(SessionFile)); } catch {} }
    }
}
