using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Windows.Forms;
using KeePassLib;
using KeePassLib.Keys;
using KeePassLib.Security;
using KeePassLib.Serialization;
using KeePassLib.Cryptography;
using KeePassLib.Cryptography.KeyDerivation;

namespace MessengerDock {
    // The KDBX format, encryption, authenticated integrity, master-key handling,
    // and protected in-memory strings are provided by the official KeePass engine.
    public sealed partial class VaultStore : IDisposable {
        public readonly string Path;
        PwDatabase database;
        byte[] diskHash;
        public bool IsOpen { get { return database!=null && database.IsOpen; } }
        public VaultStore(string path) { Path=System.IO.Path.GetFullPath(path); }
        static CompositeKey Key(string master) { var key=new CompositeKey(); key.AddUserKey(new KcpPassword(master)); return key; }
        static byte[] HashFile(string path) { using(var hash=SHA256.Create()) using(var input=File.OpenRead(path)) return hash.ComputeHash(input); }
        public void Create(string master) {
            if(File.Exists(Path)) throw new IOException("A vault already exists. Unlock it instead.");
            if(master.Length<12) throw new ArgumentException("Use at least 12 characters for your master password.");
            var next=new PwDatabase();
            try {
                Directory.CreateDirectory(System.IO.Path.GetDirectoryName(Path));
                next.New(IOConnectionInfo.FromPath(Path),Key(master));
                var kdf=new Argon2Kdf(Argon2Type.ID); var parameters=kdf.GetDefaultParameters();
                parameters.SetUInt64(Argon2Kdf.ParamMemory,64UL*1024*1024);
                parameters.SetUInt64(Argon2Kdf.ParamIterations,3);
                parameters.SetUInt32(Argon2Kdf.ParamParallelism,2);
                next.KdfParameters=parameters;
                next.RootGroup.Name="Passwords";
                next.UseFileTransactions=true; next.UseFileLocks=true;
                next.MemoryProtection.ProtectTitle=true; next.MemoryProtection.ProtectUserName=true;
                next.MemoryProtection.ProtectPassword=true; next.MemoryProtection.ProtectUrl=true; next.MemoryProtection.ProtectNotes=true;
                next.Save(null);
                Lock(); database=next; diskHash=HashFile(Path);
            } catch { next.Close(); throw; }
        }
        public void Open(string master) {
            var next=new PwDatabase();
            try {
                next.Open(IOConnectionInfo.FromPath(Path),Key(master),null);
                next.UseFileTransactions=true; next.UseFileLocks=true;
                var hash=HashFile(Path); Lock(); database=next; diskHash=hash;
            } catch { next.Close(); throw; }
        }
        // Starts over when the master password is forgotten. The old encrypted files are
        // renamed rather than deleted, so a mistaken reset can still be undone by hand.
        public string Reset() {
            Lock();
            string stamp=".reset-"+DateTime.Now.ToString("yyyyMMdd-HHmmss");
            foreach(var suffix in new[]{"",".bak"}) {
                string file=Path+suffix;
                if(File.Exists(file)) File.Move(file,Path+stamp+suffix);
            }
            diskHash=null;
            return Path+stamp;
        }
        public IEnumerable<PwEntry> Entries { get { if(!IsOpen) return Enumerable.Empty<PwEntry>(); return database.RootGroup.GetEntries(true); } }
        public PwEntry SaveEntry(PwEntry original,string title,string username,string password,string url,string notes,bool? favorite=null,string tags=null) {
            if(!IsOpen) throw new InvalidOperationException("Unlock your vault first.");
            if(String.IsNullOrWhiteSpace(title)) throw new ArgumentException("Give this login a name.");
            string normalizedTags=tags==null?null:String.Join("\n",NormalizeTags(tags));
            CheckDisk();
            var entry=new PwEntry(true,true);
            if(original!=null) { entry=original.CloneDeep(); entry.CreateBackup(database); }
            entry.Strings.Set(PwDefs.TitleField,new ProtectedString(true,title.Trim()));
            entry.Strings.Set(PwDefs.UserNameField,new ProtectedString(true,username));
            entry.Strings.Set(PwDefs.PasswordField,new ProtectedString(true,password));
            entry.Strings.Set(PwDefs.UrlField,new ProtectedString(true,url.Trim()));
            entry.Strings.Set(PwDefs.NotesField,new ProtectedString(true,notes));
            if(favorite.HasValue)entry.Strings.Set("MessengerDock.Favorite",new ProtectedString(true,favorite.Value?"1":"0"));
            if(normalizedTags!=null)entry.Strings.Set("MessengerDock.Tags",new ProtectedString(true,normalizedTags));
            entry.Touch(true);
            if(original==null) database.RootGroup.AddEntry(entry,true);
            else original.AssignProperties(entry,false,true,true);
            try { Save(); }
            catch { if(original==null) database.RootGroup.Entries.Remove(entry); else { Lock(); } throw; }
            return original ?? entry;
        }
        public static bool IsFavorite(PwEntry entry) {return entry!=null && entry.Strings.ReadSafe("MessengerDock.Favorite")=="1";}
        public static string[] NormalizeTags(string value) {
            var tags=(value??"").Split(new[]{',',';','\n','\r'},StringSplitOptions.RemoveEmptyEntries).Select(t=>t.Trim()).Where(t=>t.Length>0).Distinct(StringComparer.OrdinalIgnoreCase).OrderBy(t=>t,StringComparer.CurrentCultureIgnoreCase).ToArray();
            if(tags.Length>24 || tags.Any(t=>t.Length>48))throw new ArgumentException("Use up to 24 tags, each no longer than 48 characters.");
            return tags;
        }
        public static string[] Tags(PwEntry entry) {return entry==null?new string[0]:NormalizeTags(entry.Strings.ReadSafe("MessengerDock.Tags"));}
        public void Delete(PwEntry entry) {
            if(!IsOpen || entry==null) return;
            CheckDisk(); var parent=entry.ParentGroup;
            parent.Entries.Remove(entry);
            try { Save(); } catch { parent.AddEntry(entry,true); throw; }
        }
        void CheckDisk() {
            if(!File.Exists(Path) || diskHash==null || !HashFile(Path).SequenceEqual(diskHash))
                throw new IOException("The vault changed on disk. Lock and unlock it again before saving.");
        }
        void Save() {
            CheckDisk();
            // Backups are complete encrypted KDBX files, never text exports.
            File.Copy(Path,Path+".bak",true);
            database.Save(null); diskHash=HashFile(Path);
        }
        public void Backup(string destination) {
            if(!IsOpen) throw new InvalidOperationException("Unlock your vault first.");
            CheckDisk();
            if(String.Equals(System.IO.Path.GetFullPath(destination),Path,StringComparison.OrdinalIgnoreCase) ||
                String.Equals(System.IO.Path.GetFullPath(destination),Path+".bak",StringComparison.OrdinalIgnoreCase))
                throw new IOException("Choose a different backup location.");
            File.Copy(Path,destination,true);
        }
        public void ChangeMaster(string master) {
            if(master.Length<12) throw new ArgumentException("Use at least 12 characters.");
            CheckDisk(); var previous=database.MasterKey;
            database.MasterKey=Key(master); database.MasterKeyChanged=DateTime.UtcNow;
            try { Save(); } catch { database.MasterKey=previous; throw; }
        }
        public void Lock() { if(database!=null) { database.Close(); database=null; } if(diskHash!=null) Array.Clear(diskHash,0,diskHash.Length); diskHash=null; }
        public void Dispose() { Lock(); }
        public static string Generate(int length) {
            if(length<16 || length>128) throw new ArgumentOutOfRangeException("length");
            const string alphabet="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%&*+-_=";
            var chars=new char[length]; int count=0,limit=256-(256%alphabet.Length);
            using(var random=RandomNumberGenerator.Create()) {
                var bytes=new byte[128];
                while(count<length) { random.GetBytes(bytes); foreach(byte value in bytes) { if(value>=limit) continue; chars[count++]=alphabet[value%alphabet.Length]; if(count==length) break; } }
                Array.Clear(bytes,0,bytes.Length);
            }
            var result=new string(chars); Array.Clear(chars,0,chars.Length); return result;
        }
    }
    [Flags] public enum VaultIssue { None=0,Missing=1,Weak=2,Reused=4 }
    public static class VaultHealth {
        // A local review, not a breach check or a guarantee of password safety.
        public static Dictionary<PwEntry,VaultIssue> Analyze(IEnumerable<PwEntry> source) {
            var result=new Dictionary<PwEntry,VaultIssue>();var groups=new Dictionary<string,List<PwEntry>>(StringComparer.Ordinal);
            using(var hash=new HMACSHA256())foreach(var entry in source) {
                var value=entry.Strings.Get(PwDefs.PasswordField)??ProtectedString.Empty;
                char[] chars=value.ReadChars();byte[] bytes=null,digest=null;
                try {
                    if(chars.Length==0){result[entry]=VaultIssue.Missing;continue;}
                    result[entry]=QualityEstimation.EstimatePasswordBits(chars)<60?VaultIssue.Weak:VaultIssue.None;
                    bytes=System.Text.Encoding.UTF8.GetBytes(chars);digest=hash.ComputeHash(bytes);string key=Convert.ToBase64String(digest);
                    List<PwEntry> entries;if(!groups.TryGetValue(key,out entries)){entries=new List<PwEntry>();groups.Add(key,entries);}entries.Add(entry);
                } finally {Array.Clear(chars,0,chars.Length);if(bytes!=null)Array.Clear(bytes,0,bytes.Length);if(digest!=null)Array.Clear(digest,0,digest.Length);}
            }
            foreach(var group in groups.Values.Where(g=>g.Count>1))foreach(var entry in group)result[entry]|=VaultIssue.Reused;
            return result;
        }
        public static string Describe(VaultIssue issue) {
            var parts=new List<string>();if((issue&VaultIssue.Missing)!=0)parts.Add("Missing password");if((issue&VaultIssue.Weak)!=0)parts.Add("Weak password");if((issue&VaultIssue.Reused)!=0)parts.Add("Reused password");
            return parts.Count==0?"No local issues found":String.Join("  /  ",parts);
        }
    }
    // Vault-specific controls keep the native messenger chrome untouched.
    static class VaultGlyph {
        public static void Draw(Graphics g,string name,Rectangle bounds,Color color) {
            if(String.IsNullOrEmpty(name))return;
            var state=g.Save();g.TranslateTransform(bounds.X,bounds.Y);g.ScaleTransform(bounds.Width/24f,bounds.Height/24f);
            using(var p=new Pen(color,1.8f)) {
                p.StartCap=p.EndCap=System.Drawing.Drawing2D.LineCap.Round;p.LineJoin=System.Drawing.Drawing2D.LineJoin.Round;
                if(name=="star"||name=="star-filled") {using(var path=new System.Drawing.Drawing2D.GraphicsPath()){var points=new PointF[10];for(int i=0;i<10;i++){double angle=-Math.PI/2+i*Math.PI/5;float radius=i%2==0?10:4.5f;points[i]=new PointF(12+(float)Math.Cos(angle)*radius,12+(float)Math.Sin(angle)*radius);}path.AddPolygon(points);if(name=="star-filled")using(var brush=new SolidBrush(color))g.FillPath(brush,path);else g.DrawPath(p,path);}}
                else if(name=="sort"){g.DrawLine(p,4,6,20,6);g.DrawLine(p,4,12,15,12);g.DrawLine(p,4,18,10,18);}
                else if(name=="tag"){g.DrawLines(p,new[]{new Point(3,3),new Point(13,3),new Point(22,12),new Point(12,22),new Point(3,13),new Point(3,3)});g.DrawEllipse(p,7,7,2,2);}
                else if(name=="plus"){g.DrawLine(p,12,5,12,19);g.DrawLine(p,5,12,19,12);}
                else if(name=="copy"){using(var r=Chrome.Round(new RectangleF(8,8,12,13),2))g.DrawPath(p,r);g.DrawLines(p,new[]{new Point(15,5),new Point(15,3),new Point(3,3),new Point(3,16),new Point(5,16)});}
                else if(name=="check"){g.DrawLines(p,new[]{new Point(5,12),new Point(10,17),new Point(20,7)});}
                else if(name=="arrow"){g.DrawLine(p,5,12,19,12);g.DrawLines(p,new[]{new Point(13,6),new Point(19,12),new Point(13,18)});}
                else if(name=="lock"){g.DrawArc(p,7,2,10,14,180,180);using(var r=Chrome.Round(new RectangleF(5,10,14,11),3))g.DrawPath(p,r);g.DrawLine(p,12,14,12,17);}
                else if(name=="key"){g.DrawEllipse(p,2,6,9,9);g.DrawLine(p,11,10.5f,22,10.5f);g.DrawLine(p,17,11,17,15);g.DrawLine(p,21,11,21,14);}
                else if(name=="import"){g.DrawLines(p,new[]{new Point(5,14),new Point(5,20),new Point(20,20),new Point(20,14)});g.DrawLine(p,12,3,12,15);g.DrawLines(p,new[]{new Point(7,10),new Point(12,15),new Point(17,10)});}
                else if(name=="terminal"){using(var r=Chrome.Round(new RectangleF(2,4,20,16),3))g.DrawPath(p,r);g.DrawLines(p,new[]{new Point(6,9),new Point(9,12),new Point(6,15)});g.DrawLine(p,11,15,17,15);}
                else if(name=="export"){g.DrawLines(p,new[]{new Point(5,10),new Point(5,20),new Point(20,20),new Point(20,10)});g.DrawLine(p,12,3,12,15);g.DrawLines(p,new[]{new Point(7,8),new Point(12,3),new Point(17,8)});}
                else if(name=="trash"){g.DrawLine(p,4,6,20,6);g.DrawLines(p,new[]{new Point(6,6),new Point(7,21),new Point(17,21),new Point(18,6)});g.DrawLines(p,new[]{new Point(9,6),new Point(9,3),new Point(15,3),new Point(15,6)});g.DrawLine(p,10,10,10,17);g.DrawLine(p,14,10,14,17);}
                else if(name=="eye"||name=="eye-off"){
                    using(var path=new System.Drawing.Drawing2D.GraphicsPath()){path.AddBezier(2,12,7,3,17,3,22,12);path.AddBezier(22,12,17,21,7,21,2,12);g.DrawPath(p,path);}g.DrawEllipse(p,9,9,6,6);
                    if(name=="eye-off")g.DrawLine(p,3,3,21,21);
                }
                else if(name=="refresh"){g.DrawArc(p,4,4,16,16,35,280);g.DrawLines(p,new[]{new Point(15,3),new Point(21,4),new Point(20,10)});}
                else if(name=="history"){g.DrawArc(p,4,4,16,16,210,300);g.DrawLines(p,new[]{new Point(3,4),new Point(3,10),new Point(9,10)});g.DrawLines(p,new[]{new Point(12,7),new Point(12,12),new Point(16,14)});}
                else if(name=="search"){g.DrawEllipse(p,4,3,12,12);g.DrawLine(p,14,14,21,21);}
                else if(name=="shield"){using(var path=new System.Drawing.Drawing2D.GraphicsPath()){path.AddLines(new[]{new Point(12,2),new Point(21,6),new Point(20,14)});path.AddBezier(20,14,19,18,15,21,12,22);path.AddBezier(12,22,9,21,5,18,4,14);path.AddLine(4,14,3,6);path.CloseFigure();g.DrawPath(p,path);}g.DrawLines(p,new[]{new Point(8,12),new Point(11,15),new Point(16,9)});}
                else if(name=="more"){using(var brush=new SolidBrush(color))for(int i=0;i<3;i++)g.FillEllipse(brush,4+i*7,10,3,3);}
            }
            g.Restore(state);
        }
    }
    public sealed class VaultButton : Button {
        public bool Primary,Outlined,Danger,Navigation,Selected,Secondary;
        public string Badge;
        public string Icon;
        float hover;
        bool hovered,pressed;
        readonly System.Windows.Forms.Timer animation=new System.Windows.Forms.Timer {Interval=15};
        public VaultButton() {
            FlatStyle=FlatStyle.Flat;FlatAppearance.BorderSize=0;Cursor=Cursors.Hand;BackColor=Chrome.Color("#22211e");
            SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer,true);
            animation.Tick+=(s,e)=>{float target=hovered?1:0;hover+=(target-hover)*0.32f;if(Math.Abs(target-hover)<0.02f){hover=target;animation.Stop();}Invalidate();};
        }
        static Color Blend(Color a,Color b,float t){return Color.FromArgb((int)(a.R+(b.R-a.R)*t),(int)(a.G+(b.G-a.G)*t),(int)(a.B+(b.B-a.B)*t));}
        protected override void OnMouseEnter(EventArgs e){hovered=true;animation.Start();base.OnMouseEnter(e);}
        protected override void OnMouseLeave(EventArgs e){hovered=false;pressed=false;animation.Start();base.OnMouseLeave(e);}
        protected override void OnMouseDown(MouseEventArgs e){pressed=true;Invalidate();base.OnMouseDown(e);}
        protected override void OnMouseUp(MouseEventArgs e){pressed=false;Invalidate();base.OnMouseUp(e);}
        protected override void OnGotFocus(EventArgs e){Invalidate();base.OnGotFocus(e);}
        protected override void OnLostFocus(EventArgs e){Invalidate();base.OnLostFocus(e);}
        protected override void OnEnabledChanged(EventArgs e){Invalidate();base.OnEnabledChanged(e);}
        protected override void Dispose(bool disposing){if(disposing)animation.Dispose();base.Dispose(disposing);}
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;g.Clear(BackColor);g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            float k=DeviceDpi/96f;var rect=new RectangleF(1,1,Width-3,Height-3);
            var ink=Enabled?(Danger?Chrome.Color("#e06c6c"):Primary?Color.White:ForeColor):Chrome.Color("#8a847a");
            using(var shape=Chrome.Round(rect,6*k)){
                if(Primary){
                    Color fill=Chrome.Color(!Enabled?"#3a3834":pressed?"#493129":"#d97757");
                    if(Enabled)fill=Blend(fill,Chrome.Color("#b96348"),hover);
                    using(var brush=new SolidBrush(fill))g.FillPath(brush,shape);
                } else {
                    Color target=Chrome.Color(Danger?"#493039":pressed?"#4a4742":"#33312d");
                    Color baseline=Navigation&&Selected?Chrome.Color("#33312d"):Secondary?Chrome.Color("#33312d"):BackColor;
                    using(var brush=new SolidBrush(Blend(baseline,target,pressed?1:hover)))g.FillPath(brush,shape);
                    if(Outlined)using(var pen=new Pen(Chrome.Color("#33312d")))g.DrawPath(pen,shape);
                }
                if(Focused&&ShowFocusCues)using(var pen=new Pen(Chrome.Color("#d97757"),1f))g.DrawPath(pen,shape);
            }
            int icon=(int)(18*k),gap=(int)(8*k),textWidth=String.IsNullOrEmpty(Text)?0:TextRenderer.MeasureText(g,Text,Font,Size.Empty,TextFormatFlags.NoPadding).Width;
            textWidth=Math.Min(textWidth,Math.Max(1,Width-(int)(20*k)-(String.IsNullOrEmpty(Icon)?0:icon+gap)));
            int width=textWidth+(String.IsNullOrEmpty(Icon)?0:icon+(textWidth>0?gap:0));int x=Navigation?(int)(12*k):(Width-width)/2;
            if(Navigation){
                int badgeWidth=String.IsNullOrEmpty(Badge)?0:Math.Max((int)(24*k),TextRenderer.MeasureText(g,Badge,Font).Width+(int)(8*k));
                int textX=x+(String.IsNullOrEmpty(Icon)?0:icon+gap);
                if(!String.IsNullOrEmpty(Icon))VaultGlyph.Draw(g,Icon,new Rectangle(x,(Height-icon)/2,icon,icon),Selected?Chrome.Color("#ece8e1"):Chrome.Color("#b8b2a8"));
                TextRenderer.DrawText(g,Text,Font,new Rectangle(textX,0,Math.Max(1,Width-textX-badgeWidth-(int)(14*k)),Height),Selected?Chrome.Color("#ece8e1"):Chrome.Color("#b8b2a8"),TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding|TextFormatFlags.EndEllipsis|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix);
                if(badgeWidth>0)TextRenderer.DrawText(g,Badge,Font,new Rectangle(Width-badgeWidth-(int)(12*k),0,badgeWidth,Height),Chrome.Color("#b8b2a8"),TextFormatFlags.Right|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix);
                return;
            }
            if(!String.IsNullOrEmpty(Icon)){VaultGlyph.Draw(g,Icon,new Rectangle(x,(Height-icon)/2,icon,icon),ink);x+=icon+gap;}
            if(textWidth>0)TextRenderer.DrawText(g,Text,Font,new Rectangle(x,0,Math.Max(1,Width-x),Height),ink,TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix|TextFormatFlags.EndEllipsis);
        }
    }
    public sealed class VaultCard : Panel {
        public Color Fill=Chrome.Color("#22211e"), Stroke=Chrome.Color("#2a2926");
        public bool FocusRing,Hovered;
        public VaultCard(){DoubleBuffered=true;BackColor=Color.Transparent;}
        protected override void OnPaint(PaintEventArgs e){
            base.OnPaint(e);e.Graphics.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using(var shape=Chrome.Round(new RectangleF(1,1,Width-3,Height-3),9*DeviceDpi/96f))
            using(var brush=new SolidBrush(Fill))using(var pen=new Pen(FocusRing&&ContainsFocus?Chrome.Color("#b96348"):Hovered?Chrome.Color("#3a3834"):Stroke,1f)){
                e.Graphics.FillPath(brush,shape);e.Graphics.DrawPath(pen,shape);
            }
        }
    }
    public sealed class VaultReveal : CheckBox {
        bool hovered;
        public VaultReveal(){SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer,true);Cursor=Cursors.Hand;AutoSize=false;AccessibleName="Show password";}
        protected override void OnMouseEnter(EventArgs e){hovered=true;Invalidate();base.OnMouseEnter(e);}
        protected override void OnMouseLeave(EventArgs e){hovered=false;Invalidate();base.OnMouseLeave(e);}
        protected override void OnCheckedChanged(EventArgs e){AccessibleName=Checked?"Hide password":"Show password";Invalidate();base.OnCheckedChanged(e);}
        protected override void OnGotFocus(EventArgs e){Invalidate();base.OnGotFocus(e);}
        protected override void OnLostFocus(EventArgs e){Invalidate();base.OnLostFocus(e);}
        protected override void OnPaint(PaintEventArgs e){
            e.Graphics.Clear(BackColor);e.Graphics.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            if(hovered||Focused)using(var shape=Chrome.Round(new RectangleF(1,1,Width-3,Height-3),8*DeviceDpi/96f))using(var brush=new SolidBrush(Chrome.Color("#33312d")))e.Graphics.FillPath(brush,shape);
            int size=(int)(18*DeviceDpi/96f);VaultGlyph.Draw(e.Graphics,Checked?"eye-off":"eye",new Rectangle((Width-size)/2,(Height-size)/2,size,size),ForeColor);
            if(Focused&&ShowFocusCues)using(var shape=Chrome.Round(new RectangleF(2,2,Width-5,Height-5),6*DeviceDpi/96f))using(var pen=new Pen(Chrome.Color("#d97757")))e.Graphics.DrawPath(pen,shape);
        }
    }
    public sealed class VaultAvatar : Control {
        public bool Brand;
        public VaultAvatar(){SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer,true);}
        protected override void OnTextChanged(EventArgs e){Invalidate();base.OnTextChanged(e);}
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;g.Clear(BackColor);g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;if(!Brand){VaultGlyph.Draw(g,"key",new Rectangle(1,1,Width-2,Height-2),Chrome.Color("#b8b2a8"));return;}Color tint=Chrome.Color("#e58b6d");
            using(var shape=Chrome.Round(new RectangleF(1,1,Width-3,Height-3),12*DeviceDpi/96f))using(var brush=new SolidBrush(Color.FromArgb(255, tint.R/7+31,tint.G/7+32,tint.B/7+35)))g.FillPath(brush,shape);
            VaultGlyph.Draw(g,"shield",new Rectangle(Width/4,Height/4,Width/2,Height/2),tint);
        }
    }
    public sealed partial class VaultControl : UserControl {
        [System.Runtime.InteropServices.DllImport("user32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode,EntryPoint="SendMessageW")]
        static extern IntPtr SetCue(IntPtr handle,int message,IntPtr value,string text);
        [System.Runtime.InteropServices.DllImport("uxtheme.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        static extern int SetWindowTheme(IntPtr handle,string app,string ids);
        readonly VaultStore store;
        readonly Color sidebar=Chrome.Color("#22211e"),surface=Chrome.Color("#22211e"),card=Chrome.Color("#22211e"),muted=Chrome.Color("#b8b2a8"),text=Chrome.Color("#ece8e1");
        readonly Panel gate=new Panel(),workspace=new Panel();
        readonly TextBox master=new TextBox(),confirmation=new TextBox(),search=new TextBox();
        readonly Label gateTitle=new Label(),gateMessage=new Label(),gateError=new Label(),notice=new Label(),detailTitle=new Label();
        readonly TextBox title=new TextBox(),username=new TextBox(),password=new TextBox(),url=new TextBox(),notes=new TextBox(),tags=new TextBox();
        readonly DataGridView list=new DataGridView();
        readonly CheckBox reveal=new VaultReveal();
        readonly Panel editor=new Panel();
        VaultButton gateCancel,gateReset;
        readonly VaultButton gateAction=new VaultButton(),save=new VaultButton(),remove=new VaultButton();
        readonly Label entryCount=new Label(),emptyList=new Label();
        readonly VaultAvatar entryAvatar=new VaultAvatar();
        readonly ToolTip tips=new ToolTip {InitialDelay=450,ReshowDelay=100,AutoPopDelay=4000};
        ModernMenu vaultMenu,tagMenu,sortMenu;
        VaultButton allFilter,favoritesFilter,healthFilter,tagFilter,sortFilter,favoriteButton;
        readonly Label healthDetail=new Label(),detailSubtitle=new Label();
        string activeFilter="all",activeTag="";
        bool pendingFavorite,healthDirty=true;
        int sortMode;
        Dictionary<PwEntry,VaultIssue> health=new Dictionary<PwEntry,VaultIssue>();
        readonly System.Windows.Forms.Timer securityTimer=new System.Windows.Forms.Timer {Interval=1000};
        int hoveredRow=-1;
        PwEntry editing;
        bool dirty,loading,changingMaster,resetting;
        DateTime lastActivity=DateTime.UtcNow,clipboardExpires;
        byte[] clipboardFingerprint;
        readonly Microsoft.Win32.SessionSwitchEventHandler sessionHandler;
        int S(float value) { return (int)Math.Round(value*DeviceDpi/96f); }
        public VaultControl(string path=null,VaultOptions options=null,Action settingsChanged=null) {
            vaultOptions=options??new VaultOptions();vaultSettingsChanged=settingsChanged;
            store=new VaultStore(path ?? Storage.FilePath("Passwords.kdbx"));
            AutoScaleMode=AutoScaleMode.None; Dock=DockStyle.Fill; Size=new Size(900,700); workspace.Size=Size; gate.Size=Size; BackColor=surface; ForeColor=text; Font=Face(10); DoubleBuffered=true;
            BuildGate(); BuildWorkspace(); Controls.Add(workspace); Controls.Add(gate);
            ConfigureVaultMenu();RefreshVaultStatus();HookActivity(this);BuildDropTarget(); RenderGate();
            securityTimer.Tick+=(s,e)=>{ ClearExpiredClipboard(); if(store.IsOpen && AfkFor(EffectiveAutoLockMinutes(vaultOptions))) LockVault(); };
            securityTimer.Start();
            sessionHandler=(sender,e)=>{ if(e.Reason==Microsoft.Win32.SessionSwitchReason.SessionLock && IsHandleCreated && !IsDisposed) BeginInvoke((Action)LockVault); };
            Microsoft.Win32.SystemEvents.SessionSwitch+=sessionHandler;
        }
        void HookActivity(Control control) {
            control.MouseDown+=(s,e)=>Touch(); control.KeyDown+=(s,e)=>Touch(); control.MouseWheel+=(s,e)=>Touch();
            foreach(Control child in control.Controls) HookActivity(child);
        }
        void Touch() { lastActivity=DateTime.UtcNow; }
        Font Face(float points,bool bold=false) {return new Font(points>=18?(bold?"Segoe UI Variable Display Semib":"Segoe UI Variable Display"):(bold?"Segoe UI Variable Text Semibold":"Segoe UI Variable Text"),S(points*4f/3f),FontStyle.Regular,GraphicsUnit.Pixel);}
        Label Label(string value,int size=10,bool bold=false) { return new Label {Text=value,AutoSize=true,ForeColor=bold?text:muted,Font=Face(size,bold),Margin=new Padding(0,S(5),0,S(7))}; }
        Control Input(TextBox input,bool secret=false,bool multiline=false,Action copy=null,string caption=null) {
            Color fieldSurface=input==master||input==confirmation?surface:caption==null?card:Chrome.Color("#22211e");
            input.BorderStyle=BorderStyle.None;input.BackColor=fieldSurface;input.ForeColor=text;input.Font=Face(10.5f);
            input.AccessibleName=input==master?"Master password":input==confirmation?"Confirm master password":input==password?"Password":input==notes?"Notes":input.AccessibleName;
            input.UseSystemPasswordChar=secret;input.Multiline=multiline;input.Margin=Padding.Empty;
            if(input==password)input.Font=new Font("Cascadia Mono",S(14),FontStyle.Regular,GraphicsUnit.Pixel);
            int height=caption!=null?(multiline?96:62):(multiline?108:48);
            var frame=new VaultCard {Dock=DockStyle.Fill,Height=S(height),MinimumSize=new Size(0,S(height)),Margin=new Padding(0,0,0,S(caption!=null?6:16)),FocusRing=true,Fill=fieldSurface,Stroke=fieldSurface};
            if(caption!=null){var label=Label(caption,9);label.BackColor=fieldSurface;label.Location=new Point(S(14),S(8));label.Margin=Padding.Empty;frame.Controls.Add(label);}
            int reserve=copy!=null?(secret?88:48):0,top=caption!=null?31:15;
            Action layout=()=>input.SetBounds(S(14),S(top),Math.Max(1,frame.ClientSize.Width-S(28+reserve)),multiline?Math.Max(S(24),frame.Height-S(top+14)):input.PreferredHeight);
            frame.Controls.Add(input);
            if(copy!=null){
                var copyButton=Button("",()=>copy(),false,36,"copy");copyButton.BackColor=fieldSurface;copyButton.Height=S(36);copyButton.AccessibleName="Copy "+(secret?"password":"username");tips.SetToolTip(copyButton,copyButton.AccessibleName);frame.Controls.Add(copyButton);
                Action placeCopy=()=>copyButton.Location=new Point(Math.Max(0,frame.Width-S(48)),S(caption!=null?14:6));frame.Resize+=(sender,e)=>placeCopy();placeCopy();
                if(secret){reveal.Size=new Size(S(36),S(36));reveal.BackColor=fieldSurface;reveal.ForeColor=muted;reveal.CheckedChanged+=(sender,e)=>{password.UseSystemPasswordChar=!reveal.Checked;tips.SetToolTip(reveal,reveal.Checked?"Hide password":"Show password");};tips.SetToolTip(reveal,"Show password");frame.Controls.Add(reveal);Action placeEye=()=>reveal.Location=new Point(Math.Max(0,frame.Width-S(88)),S(caption!=null?14:6));frame.Resize+=(sender,e)=>placeEye();placeEye();}
            }
            frame.Resize+=(sender,e)=>layout();layout();
            Action hoverState=()=>{frame.Hovered=frame.ClientRectangle.Contains(frame.PointToClient(Cursor.Position));frame.Invalidate();};
            frame.MouseEnter+=(sender,e)=>hoverState();frame.MouseLeave+=(sender,e)=>hoverState();
            foreach(Control child in frame.Controls){child.MouseEnter+=(sender,e)=>hoverState();child.MouseLeave+=(sender,e)=>hoverState();}
            input.GotFocus+=(sender,e)=>frame.Invalidate();input.LostFocus+=(sender,e)=>frame.Invalidate();frame.Click+=(sender,e)=>input.Focus();
            input.TextChanged+=(sender,e)=>{Touch();if(!loading && store.IsOpen && workspace.Visible && input!=search && input!=master && input!=confirmation){dirty=true;save.Enabled=true;SetNotice("Unsaved changes");healthDetail.Text="Save changes to refresh password health";}};
            return frame;
        }
        VaultButton Button(string label,Action action,bool primary=false,int width=110,string icon=null) {
            var button=new VaultButton {Text=label,Icon=icon,Primary=primary,ForeColor=text,BackColor=surface,Font=Face(9.5f,true),Size=new Size(S(width),S(38)),Margin=new Padding(0,0,S(8),S(8)),TabStop=true};
            button.Click+=(sender,e)=>{Touch();action();};return button;
        }
        void Error(Exception error) {
            notice.ForeColor=Chrome.Color("#e06c6c"); notice.Text=error is IOException || error is ArgumentException?error.Message:"That action could not be completed. Your saved vault has been kept. Lock and unlock to try again.";
        }
        void BuildGate() {
            gate.Dock=DockStyle.Fill;gate.BackColor=surface;gate.AutoScroll=true;
            var box=new VaultCard {Name="UnlockCard",Width=S(432),Padding=new Padding(S(28)),Fill=card,Stroke=card};
            var form=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,ColumnCount=1,BackColor=card,Margin=Padding.Empty};
            form.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            var identity=new Panel {Dock=DockStyle.Fill,Height=S(28),Margin=new Padding(0,0,0,S(16)),BackColor=card};
            var emblem=new VaultAvatar {Size=new Size(S(18),S(18)),BackColor=card,Location=new Point(0,S(2))};identity.Controls.Add(emblem);
            var identityLabel=Label("PERSONAL VAULT",9,true);identityLabel.BackColor=card;identityLabel.Location=new Point(S(27),S(1));identityLabel.Margin=Padding.Empty;identity.Controls.Add(identityLabel);form.Controls.Add(identity);
            gateTitle.AutoSize=true;gateTitle.MaximumSize=new Size(S(390),0);gateTitle.ForeColor=text;gateTitle.Font=Face(27,true);gateTitle.Margin=Padding.Empty;form.Controls.Add(gateTitle);
            gateMessage.MaximumSize=new Size(S(390),0);gateMessage.AutoSize=true;gateMessage.ForeColor=muted;gateMessage.Margin=new Padding(0,S(8),0,S(24));form.Controls.Add(gateMessage);
            form.Controls.Add(Label("Master password",10,true));form.Controls.Add(Input(master,true));
            confirmation.Tag=Label("Confirm master password",10,true);form.Controls.Add((Label)confirmation.Tag);form.Controls.Add(Input(confirmation,true));
            gateAction.Text="Unlock vault";gateAction.Icon="arrow";gateAction.Primary=true;gateAction.ForeColor=text;gateAction.BackColor=card;gateAction.Font=Face(10,true);gateAction.Dock=DockStyle.Fill;gateAction.Height=S(46);gateAction.Margin=new Padding(0,S(6),0,S(8));gateAction.Click+=(sender,e)=>UnlockOrCreate();form.Controls.Add(gateAction);
            gateCancel=Button("Cancel",()=>{if(resetting){resetting=false;RenderGate();master.Focus();return;}changingMaster=false;master.Clear();confirmation.Clear();gate.Visible=false;workspace.Visible=true;workspace.BringToFront();FocusVault();},false,110);gateCancel.BackColor=card;gateCancel.Dock=DockStyle.Fill;form.Controls.Add(gateCancel);
            gateReset=Button("Forgot it? Start a new vault",ResetVault,false,110);gateReset.BackColor=card;gateReset.Dock=DockStyle.Fill;gateReset.AccessibleName="Forgot master password, start a new vault";form.Controls.Add(gateReset);
            gateError.AutoSize=true;gateError.MaximumSize=new Size(S(390),0);gateError.ForeColor=Chrome.Color("#e06c6c");gateError.Margin=new Padding(0,S(8),0,0);gateError.Visible=false;gateError.TextChanged+=(sender,e)=>gateError.Visible=gateError.Text.Length>0;form.Controls.Add(gateError);
            var foot=Label("Encrypted on this device",9);gateFoot=foot;foot.MaximumSize=new Size(S(390),0);foot.Margin=new Padding(0,S(16),0,0);form.Controls.Add(foot);
            box.Controls.Add(form);gate.Controls.Add(box);
            bool arranging=false;
            Action layout=()=>{if(arranging)return;arranging=true;try {
                box.Width=Math.Min(S(432),Math.Max(S(280),gate.ClientSize.Width-S(40)));
                int inner=Math.Max(1,box.Width-box.Padding.Horizontal);
                gateTitle.MaximumSize=gateMessage.MaximumSize=gateError.MaximumSize=foot.MaximumSize=new Size(inner,0);
                box.Height=form.PreferredSize.Height+box.Padding.Vertical;
                box.Left=Math.Max(S(20),(gate.ClientSize.Width-box.Width)/2);
                box.Top=Math.Max(S(24),(gate.ClientSize.Height-box.Height)/2);
            }finally{arranging=false;}};
            gate.Resize+=(sender,e)=>layout();form.SizeChanged+=(sender,e)=>layout();gate.VisibleChanged+=(sender,e)=>layout();layout();
            master.KeyDown+=(sender,e)=>{if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;if(confirmation.Visible)confirmation.Focus();else UnlockOrCreate();}};
            confirmation.KeyDown+=(sender,e)=>{if(e.KeyCode==Keys.Enter){e.SuppressKeyPress=true;UnlockOrCreate();}};
        }
        void RenderGate() {
            bool creating=!File.Exists(store.Path),choosing=creating||changingMaster||resetting;
            gateTitle.Text=resetting?"Start a new vault":changingMaster?"Change master password":creating?"Set up your vault":"Unlock your vault";
            gateMessage.Text=resetting?"Choose a new master password of at least 12 characters. The current vault, with its logins and SSH keys, is set aside and won't open here again.":changingMaster?"Choose a new master password of at least 12 characters. Existing backups keep their original master password.":creating?"Keep your logins encrypted on this device. Choose a master password of at least 12 characters and keep it safe; it cannot be recovered.":"Enter your master password to access your logins.";
            gateCancel.Visible=changingMaster||resetting; gateReset.Visible=!choosing;
            confirmation.Parent.Visible=choosing; ((Label)confirmation.Tag).Visible=choosing;
            gateAction.Text=resetting?"Erase and start new vault":changingMaster?"Change password":creating?"Create vault":"Unlock vault";
            master.Clear(); confirmation.Clear(); gateError.Text=""; gate.Visible=true; workspace.Visible=false;
            gate.BringToFront();
        }
        void ResetVault() { resetting=true; RenderGate(); master.Focus(); }
        void UnlockOrCreate() {
            bool creating=!File.Exists(store.Path)||resetting;
            if((creating||changingMaster) && master.Text!=confirmation.Text) {gateError.Text="The master passwords don't match.";return;}
            if((creating||changingMaster) && master.Text.Length<12) {gateError.Text="Use at least 12 characters for your master password.";return;}
            gateAction.Enabled=false; UseWaitCursor=true;
            try {
                if(changingMaster) store.ChangeMaster(master.Text);
                else if(resetting) {store.Reset();resetting=false;editing=null;dirty=false;store.Create(master.Text);}
                else if(creating) store.Create(master.Text); else store.Open(master.Text);
                changingMaster=false;resetting=false; master.Clear();confirmation.Clear();gateError.Text="";
                gate.Visible=false;workspace.Visible=true;workspace.BringToFront();Touch();
                loading=true;search.Clear();loading=false; RefreshEntries(null);RefreshVaultStatus(); SetNotice("Unlocked  ·  Locks after "+AutoLockText(EffectiveAutoLockMinutes(vaultOptions))+" away from keyboard and mouse");
            } catch(Exception error) {
                gateError.Text=creating||changingMaster?(error is IOException?error.Message:"Could not save the vault. Check the folder and try again."):"Could not unlock. Check your master password and that this is a valid vault.";
                master.Clear();confirmation.Clear();
            } finally {gateAction.Enabled=true;UseWaitCursor=false;}
        }
        void BuildWorkspace() {
            workspace.Dock=DockStyle.Fill;workspace.BackColor=surface;
            vaultMenu=new ModernMenu();vaultMenu.Items.Add("Export encrypted backup",null,(sender,e)=>Backup());vaultMenu.Items.Add("Change master password",null,(sender,e)=>ChangeMaster());
            var settings=Button("",()=>{},false,32,"more");settings.BackColor=sidebar;settings.AccessibleName="Vault options";tips.SetToolTip(settings,"Vault options");settings.Click+=(sender,e)=>vaultMenu.Show(settings,Point.Empty,ToolStripDropDownDirection.AboveRight);
            var lockButton=Button("",LockVault,false,32,"lock");lockButton.BackColor=sidebar;lockButton.AccessibleName="Lock vault";tips.SetToolTip(lockButton,"Lock your vault");
            notice.Dock=DockStyle.Bottom;notice.Height=S(30);notice.Padding=new Padding(S(22),S(6),S(12),0);notice.ForeColor=muted;notice.Font=Face(8.5f);notice.AutoEllipsis=true;workspace.Controls.Add(notice);
            var split=new SplitContainer {Name="VaultSplit",Size=new Size(S(850),S(500)),Dock=DockStyle.Fill,BackColor=Chrome.Color("#1b1a18"),SplitterWidth=S(1),FixedPanel=FixedPanel.Panel1,Panel1MinSize=S(190),Panel2MinSize=S(280)};
            split.SplitterDistance=S(242);workspace.Controls.Add(split);split.BringToFront();
            var left=split.Panel1;left.BackColor=sidebar;left.Padding=new Padding(S(12),S(18),S(12),0);
            var searchBox=new Panel {Dock=DockStyle.Top,Height=S(286),BackColor=sidebar};
            var searchFrame=Input(search);searchFrame.Dock=DockStyle.Top;searchFrame.Height=S(44);searchFrame.MinimumSize=new Size(0,S(44));searchBox.Controls.Add(searchFrame);
            search.AccessibleName="Search logins";search.HandleCreated+=(sender,e)=>SetCue(search.Handle,0x1501,new IntPtr(1),"Search your vault");
            entryCount.Text="All logins";entryCount.Font=Face(10,true);entryCount.ForeColor=text;entryCount.SetBounds(S(8),S(258),S(140),S(26));searchBox.Controls.Add(entryCount);
            allFilter=Button("All logins",()=>SetFilter("all"),false,210,"key");favoritesFilter=Button("Favorites",()=>SetFilter("favorites"),false,210,"star");healthFilter=Button("Password health",()=>SetFilter("health"),false,210,"shield");sshFilter=Button("SSH keys",()=>SetFilter("ssh"),false,210,"terminal");
            tagFilter=Button("All tags",ShowTagMenu,false,210,"tag");sortFilter=Button("",ShowSortMenu,false,30,"sort");sortFilter.AccessibleName="Sort logins";tips.SetToolTip(sortFilter,"Sort logins");
            var nav=new[]{allFilter,favoritesFilter,healthFilter,sshFilter,tagFilter};for(int i=0;i<nav.Length;i++){nav[i].BackColor=sidebar;nav[i].Navigation=true;nav[i].Font=Face(10);nav[i].Height=S(34);nav[i].Location=new Point(0,S(54+i*36));searchBox.Controls.Add(nav[i]);}
            var add=Button("",NewEntry,false,30,"plus");add.AccessibleName="New login";add.BackColor=sidebar;tips.SetToolTip(add,"New login");searchBox.Controls.Add(add);sortFilter.BackColor=sidebar;searchBox.Controls.Add(sortFilter);
            Action navLayout=()=>{foreach(var button in nav)button.Width=searchBox.Width;add.Location=new Point(searchBox.Width-S(32),S(247));sortFilter.Location=new Point(searchBox.Width-S(66),S(247));entryCount.Width=Math.Max(1,searchBox.Width-S(78));};searchBox.Resize+=(sender,e)=>navLayout();navLayout();
            tagMenu=new ModernMenu();sortMenu=new ModernMenu();
            var vaultFooter=new Panel {Name="VaultFooter",Dock=DockStyle.Bottom,Height=S(60),BackColor=sidebar};
            var vaultTitle=Label("Passwords",10,true);vaultTitle.AutoSize=false;vaultTitle.AutoEllipsis=true;vaultFooter.Controls.Add(vaultTitle);
            var local=Label("Encrypted on this device",8);localStatus=local;local.AutoSize=false;local.AutoEllipsis=true;tips.SetToolTip(local,"Encrypted on this device");vaultFooter.Controls.Add(local);
            settings.Height=S(32);lockButton.Height=S(32);vaultFooter.Controls.Add(settings);vaultFooter.Controls.Add(lockButton);
            Action vaultFooterLayout=()=>{int actionsLeft=vaultFooter.Width-S(68);vaultTitle.SetBounds(S(8),S(12),Math.Max(1,actionsLeft-S(12)),S(20));local.SetBounds(S(8),S(32),Math.Max(1,actionsLeft-S(12)),S(18));settings.Location=new Point(actionsLeft,S(15));lockButton.Location=new Point(actionsLeft+S(36),S(15));};
            vaultFooter.Resize+=(sender,e)=>vaultFooterLayout();vaultFooterLayout();
            list.Dock=DockStyle.Fill;list.BackgroundColor=sidebar;list.BorderStyle=BorderStyle.None;list.AllowUserToAddRows=false;list.AllowUserToDeleteRows=false;list.AllowUserToResizeRows=false;list.AllowUserToResizeColumns=false;list.RowHeadersVisible=false;list.ColumnHeadersVisible=false;list.MultiSelect=false;list.ReadOnly=true;list.SelectionMode=DataGridViewSelectionMode.FullRowSelect;list.AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.Fill;list.ScrollBars=ScrollBars.Vertical;list.CellBorderStyle=DataGridViewCellBorderStyle.None;list.EnableHeadersVisualStyles=false;
            list.DefaultCellStyle=new DataGridViewCellStyle {BackColor=sidebar,ForeColor=text,SelectionBackColor=card,SelectionForeColor=text};list.RowTemplate.Height=S(70);list.Columns.Add("Login","Login");list.CellPainting+=PaintLogin;
            list.CellMouseEnter+=(sender,e)=>{if(e.RowIndex>=0){hoveredRow=e.RowIndex;list.Cursor=Cursors.Hand;list.InvalidateRow(e.RowIndex);}};list.CellMouseLeave+=(sender,e)=>{hoveredRow=-1;list.Cursor=Cursors.Default;if(e.RowIndex>=0)list.InvalidateRow(e.RowIndex);};
            left.Controls.Add(list);left.Controls.Add(searchBox);left.Controls.Add(vaultFooter);
            emptyList.Text="Your vault starts here.\nAdd your first login with + above.";emptyList.ForeColor=muted;emptyList.Font=Face(9);emptyList.TextAlign=ContentAlignment.TopCenter;emptyList.Dock=DockStyle.Top;emptyList.Height=S(80);list.Controls.Add(emptyList);
            editor.HandleCreated+=(sender,e)=>SetWindowTheme(editor.Handle,"DarkMode_Explorer",null);list.HandleCreated+=(sender,e)=>SetWindowTheme(list.Handle,"DarkMode_Explorer",null);
            editor.Dock=DockStyle.Fill;editor.BackColor=surface;editor.AutoScroll=true;editor.Padding=new Padding(S(22),S(18),S(20),S(12));split.Panel2.Controls.Add(editor);
            var fields=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,ColumnCount=1,Padding=new Padding(0,0,S(4),0)};fields.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            var detailHead=new Panel {Dock=DockStyle.Fill,Height=S(64),Margin=Padding.Empty};
            entryAvatar.BackColor=surface;entryAvatar.Font=Face(22,true);entryAvatar.SetBounds(0,S(9),S(22),S(22));detailHead.Controls.Add(entryAvatar);
            detailTitle.Text="New login";detailTitle.AutoSize=false;detailTitle.AutoEllipsis=true;detailTitle.Font=Face(21,true);detailTitle.SetBounds(S(32),0,S(280),S(36));detailHead.Controls.Add(detailTitle);favoriteButton=Button("",ToggleFavorite,false,34,"star");favoriteButton.AccessibleName="Add to favorites";detailHead.Controls.Add(favoriteButton);tips.SetToolTip(favoriteButton,"Add to favorites");
            detailHead.Resize+=(sender,e)=>{detailTitle.Width=Math.Max(1,detailHead.Width-S(76));favoriteButton.Location=new Point(detailHead.Width-S(36),0);};
            detailSubtitle.Text="Login  /  Personal vault";detailSubtitle.AutoSize=true;detailSubtitle.ForeColor=muted;detailSubtitle.Font=Face(9);detailSubtitle.Location=new Point(S(34),S(36));detailHead.Controls.Add(detailSubtitle);fields.Controls.Add(detailHead);
            var identity=new TableLayoutPanel {Dock=DockStyle.Fill,AutoSize=true,ColumnCount=2,Margin=Padding.Empty};
            identity.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));identity.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,0));
            title.AccessibleName="Name";url.AccessibleName="Website";
            var nameField=Input(title,false,false,null,"Name");var siteField=Input(url,false,false,null,"Website");identity.Controls.Add(nameField,0,0);identity.Controls.Add(siteField,0,1);fields.Controls.Add(identity);BuildSshFields(fields);
            bool paired=false;
            Action identityLayout=()=>{bool wide=identity.Width>=S(500);if(wide==paired)return;paired=wide;identity.SuspendLayout();identity.ColumnStyles[0].Width=wide?50:100;identity.ColumnStyles[1].Width=wide?50:0;identity.SetCellPosition(siteField,new TableLayoutPanelCellPosition(wide?1:0,wide?0:1));nameField.Margin=new Padding(0,0,wide?S(6):0,S(6));identity.ResumeLayout(true);};
            identity.Resize+=(sender,e)=>identityLayout();
            AddField(fields,"Username or email",username);
            fields.Controls.Add(Input(password,true,false,()=>Copy(password.Text),"Password"));
            strength.Dock=DockStyle.Fill;strength.Height=S(32);strength.Margin=new Padding(0,0,0,S(6));strength.BackColor=surface;strength.Font=Face(9);fields.Controls.Add(strength);password.TextChanged+=(s,e)=>UpdateStrength();
            var generate=Button("Generate a new password",()=>password.Text=VaultStore.Generate(24),false,216,"refresh");generatePassword=generate;generate.ForeColor=Chrome.Color("#e58b6d");generate.Height=S(30);generate.Margin=new Padding(0,-S(2),0,S(8));fields.Controls.Add(generate);
            healthDetail.Dock=DockStyle.Fill;healthDetail.Height=S(44);healthDetail.Font=Face(9);healthDetail.ForeColor=muted;healthDetail.AutoEllipsis=true;healthDetail.Padding=new Padding(S(2),S(4),0,0);healthDetail.Text="Local checks only";fields.Controls.Add(healthDetail);
            tags.AccessibleName="Tags";fields.Controls.Add(Input(tags,false,false,null,"Tags  /  separate with commas"));tips.SetToolTip(tags,"Use tags such as Personal, Work, or Gaming. Search and filter by tag.");
            var notesFrame=Input(notes,false,true,null,"Notes");fields.Controls.Add(notesFrame);
            Action notesLayout=()=>{int other=fields.Height-notesFrame.Height;int available=editor.ClientSize.Height-editor.Padding.Vertical-other;int height=Math.Max(S(96),Math.Min(S(128),available));if(notesFrame.Height!=height){notesFrame.MinimumSize=new Size(0,height);notesFrame.Height=height;}};
            editor.Resize+=(sender,e)=>notesLayout();identity.SizeChanged+=(sender,e)=>notesLayout();notes.ScrollBars=ScrollBars.None;notes.HandleCreated+=(sender,e)=>SetWindowTheme(notes.Handle,"DarkMode_Explorer",null);
            var buttons=new Panel {Dock=DockStyle.Fill};
            save.Text="Save changes";save.Icon="check";save.Primary=true;save.BackColor=surface;save.Font=Face(9.5f,true);save.Size=new Size(S(136),S(38));save.ForeColor=text;save.Click+=(sender,e)=>SaveEntry();buttons.Controls.Add(save);
            var discard=Button("Discard",()=>LoadEntry(editing),false,76);discard.ForeColor=text;discard.Secondary=true;buttons.Controls.Add(discard);
            remove.Text="";remove.Icon="trash";remove.Danger=true;remove.AccessibleName="Delete login";tips.SetToolTip(remove,"Delete login");remove.BackColor=surface;remove.Font=Face(9.5f,true);remove.ForeColor=text;remove.Size=new Size(S(36),S(38));remove.Click+=(sender,e)=>DeleteEntry();buttons.Controls.Add(remove);
            historyButton=Button("",ShowHistory,false,32,"history");historyButton.AccessibleName="View login history";tips.SetToolTip(historyButton,"View encrypted login history");buttons.Controls.Add(historyButton);
            var footer=new Panel {Dock=DockStyle.Bottom,BackColor=surface,Height=S(70),Padding=new Padding(S(24),S(14),S(24),S(12))};footer.Controls.Add(buttons);split.Panel2.Controls.Add(footer);
            Action footerLayout=()=>{save.Location=new Point(buttons.Width-save.Width,0);discard.Location=new Point(save.Left-S(84),S(1));remove.Location=Point.Empty;historyButton.Location=new Point(S(44),S(1));};buttons.Resize+=(sender,e)=>footerLayout();footerLayout();
            footer.Paint+=(sender,e)=>{using(var pen=new Pen(Chrome.Color("#1b1a18")))e.Graphics.DrawLine(pen,0,0,footer.Width,0);};
            editor.Controls.Add(fields);FinishSshFields();
            search.TextChanged+=(sender,e)=>{if(!loading && store.IsOpen)RefreshEntries(editing);};
            list.SelectionChanged+=(sender,e)=>{if(loading||list.SelectedRows.Count==0)return;var entry=list.SelectedRows[0].Tag as PwEntry;if(entry==editing)return;if(!DiscardChanges()){RefreshEntries(editing);return;}LoadEntry(entry);};
        }
        void PaintLogin(object sender,DataGridViewCellPaintingEventArgs e) {
            if(e.RowIndex<0||e.ColumnIndex<0)return;e.Handled=true;e.PaintBackground(e.ClipBounds,false);
            var entry=list.Rows[e.RowIndex].Tag as PwEntry;if(entry==null)return;
            var g=e.Graphics;g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            var bounds=e.CellBounds;bool selected=list.Rows[e.RowIndex].Selected;
            string name=entry.Strings.ReadSafe(PwDefs.TitleField),user=entry.Strings.ReadSafe(PwDefs.UserNameField);
            using(var shape=Chrome.Round(new RectangleF(bounds.X+1,bounds.Y+S(3),bounds.Width-3,bounds.Height-S(6)),S(10)))
            using(var brush=new SolidBrush(selected?Chrome.Color("#493129"):hoveredRow==e.RowIndex?Chrome.Color("#2a2926"):sidebar)){
                g.FillPath(brush,shape);
            }
            bool key=SshKey.IsSshKey(entry);if(key){string host=entry.Strings.ReadSafe(PwDefs.UrlField);user=host.Length>0?host:user.Length>0?user:"SSH key";}
            var icon=new Rectangle(bounds.X+S(12),bounds.Y+S(24),S(18),S(18));VaultGlyph.Draw(g,key?"terminal":"key",icon,muted);
            int x=icon.Right+S(10),width=Math.Max(1,bounds.Right-x-S(24));
            if(VaultStore.IsFavorite(entry))VaultGlyph.Draw(g,"star-filled",new Rectangle(bounds.Right-S(22),bounds.Y+S(25),S(13),S(13)),Chrome.Color("#d9a657"));
            using(var font=Face(10,true))TextRenderer.DrawText(g,name,font,new Rectangle(x,bounds.Y+S(13),width,S(24)),text,TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix|TextFormatFlags.SingleLine);
            using(var font=Face(9))TextRenderer.DrawText(g,String.IsNullOrEmpty(user)?"No username":user,font,new Rectangle(x,bounds.Y+S(37),width,S(21)),muted,TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix|TextFormatFlags.SingleLine);
        }
        void AddField(TableLayoutPanel table,string label,TextBox input) {input.AccessibleName=label;table.Controls.Add(Input(input,false,false,input==username?(Action)(()=>Copy(username.Text)):null,label));}
        void SetNotice(string message) {notice.ForeColor=muted;notice.Text=message;}
        bool DiscardChanges() {return !dirty || MessageBox.Show(FindForm(),"Discard the unsaved edits to this login?","Unsaved changes",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)==DialogResult.OK;}
        void NewEntry() {if(DiscardChanges()){if(activeFilter=="health"){activeFilter="all";RefreshEntries(editing);}list.ClearSelection();LoadEntry(null);tags.Text=activeTag;if(activeFilter=="favorites"){pendingFavorite=true;UpdateFavorite();}title.Focus();}}
        void SetFilter(string filter) {activeFilter=filter;RefreshEntries(editing);}
        void SetTag(string tag) {activeTag=tag;RefreshEntries(editing);}
        void ShowTagMenu() {
            Touch();tagMenu.Items.Clear();tagMenu.Items.Add("All tags",null,(sender,e)=>SetTag(""));
            foreach(string tag in store.Entries.SelectMany(VaultStore.Tags).Distinct(StringComparer.OrdinalIgnoreCase).OrderBy(t=>t,StringComparer.CurrentCultureIgnoreCase)) {
                string selected=tag;tagMenu.Items.Add(tag.Replace("&","&&"),null,(sender,e)=>SetTag(selected));
            }
            tagMenu.Show(tagFilter,new Point(0,tagFilter.Height));
        }
        void ShowSortMenu() {
            Touch();sortMenu.Items.Clear();sortMenu.Items.Add("Name A to Z",null,(sender,e)=>{sortMode=0;RefreshEntries(editing);});sortMenu.Items.Add("Recently updated",null,(sender,e)=>{sortMode=1;RefreshEntries(editing);});sortMenu.Show(sortFilter,new Point(0,sortFilter.Height));
        }
        void ToggleFavorite() {
            pendingFavorite=!pendingFavorite;UpdateFavorite();dirty=true;save.Enabled=true;SetNotice("Unsaved changes");
        }
        void UpdateFavorite() {favoriteButton.ForeColor=pendingFavorite?Chrome.Color("#d9a657"):muted;favoriteButton.Icon=pendingFavorite?"star-filled":"star";favoriteButton.AccessibleName=pendingFavorite?"Remove from favorites":"Add to favorites";tips.SetToolTip(favoriteButton,favoriteButton.AccessibleName);favoriteButton.Invalidate();}
        void RefreshEntries(PwEntry select) {
            loading=true;list.Rows.Clear();hoveredRow=-1;string query=search.Text.Trim();var entries=store.Entries.ToList();var logins=entries.Where(e=>!SshKey.IsSshKey(e)).ToList();if(healthDirty||health.Count!=logins.Count){health=VaultHealth.Analyze(logins);healthDirty=false;}
            allFilter.Selected=activeFilter=="all";favoritesFilter.Selected=activeFilter=="favorites";healthFilter.Selected=activeFilter=="health";sshFilter.Selected=activeFilter=="ssh";allFilter.Badge=logins.Count.ToString();sshFilter.Badge=(entries.Count-logins.Count).ToString();
            tips.SetToolTip(healthFilter,health.Count(p=>(p.Value&VaultIssue.Weak)!=0)+" weak, "+health.Count(p=>(p.Value&VaultIssue.Reused)!=0)+" reused, "+health.Count(p=>(p.Value&VaultIssue.Missing)!=0)+" missing. Local checks only.");
            favoritesFilter.Badge=entries.Count(VaultStore.IsFavorite).ToString();healthFilter.Badge=health.Count(p=>p.Value!=VaultIssue.None).ToString();
            tagFilter.Text=activeTag.Length==0?"All tags":"Tag: "+activeTag;tagFilter.Selected=activeTag.Length>0;foreach(var button in new[]{allFilter,favoritesFilter,healthFilter,sshFilter,tagFilter})button.Invalidate();
            IEnumerable<PwEntry> ordered=sortMode==0?entries.OrderBy(e=>e.Strings.ReadSafe(PwDefs.TitleField),StringComparer.CurrentCultureIgnoreCase):entries.OrderByDescending(e=>e.LastModificationTime);
            foreach(var entry in ordered) {
                string label=entry.Strings.ReadSafe(PwDefs.TitleField),user=entry.Strings.ReadSafe(PwDefs.UserNameField),site=entry.Strings.ReadSafe(PwDefs.UrlField);var itemTags=VaultStore.Tags(entry);
                if((activeFilter=="ssh")!=SshKey.IsSshKey(entry) && activeFilter!="favorites")continue;
                if(activeFilter=="favorites"&&!VaultStore.IsFavorite(entry) || activeFilter=="health"&&health[entry]==VaultIssue.None)continue;
                if(activeTag.Length>0&&!itemTags.Contains(activeTag,StringComparer.OrdinalIgnoreCase))continue;
                if(query.Length>0&&(label+"\n"+user+"\n"+site+"\n"+String.Join("\n",itemTags)).IndexOf(query,StringComparison.CurrentCultureIgnoreCase)<0)continue;
                int row=list.Rows.Add(label+"\n"+user);list.Rows[row].Tag=entry;
            }
            list.ClearSelection();var selected=list.Rows.Cast<DataGridViewRow>().FirstOrDefault(r=>r.Tag==select);
            if(selected==null&&list.Rows.Count>0&&!dirty)selected=list.Rows[0];if(selected!=null)selected.Selected=true;
            entryCount.Text=(activeFilter=="ssh"?"SSH keys  ":"Logins  ")+list.Rows.Count;emptyList.Text=activeFilter=="ssh"&&query.Length==0&&activeTag.Length==0?"No SSH keys yet.\nUse + above, then import your\nkey files or generate a new key.":entries.Count==0?"Your vault starts here.\nAdd your first login with + above.":(activeFilter=="health"&&query.Length==0&&activeTag.Length==0?"No local issues found.\nChecks cover weak, reused,\nand missing passwords.":"No matching logins.\nTry another view, tag, or search.");emptyList.Visible=list.Rows.Count==0;
            loading=false;if(!dirty)LoadEntry(selected==null?null:selected.Tag as PwEntry);
        }
        void LoadEntry(PwEntry entry) {
            loading=true;editing=entry;reveal.Checked=false;
            foreach(var pair in new[]{Tuple.Create(title,PwDefs.TitleField),Tuple.Create(username,PwDefs.UserNameField),Tuple.Create(password,PwDefs.PasswordField),Tuple.Create(url,PwDefs.UrlField),Tuple.Create(notes,PwDefs.NotesField)}) pair.Item1.Text=entry==null?"":entry.Strings.ReadSafe(pair.Item2);
            LoadSsh(entry);
            tags.Text=String.Join(", ",VaultStore.Tags(entry));pendingFavorite=VaultStore.IsFavorite(entry);UpdateFavorite();
            VaultIssue issue;healthDetail.Text=entry==null?"Local checks run after saving":(health.TryGetValue(entry,out issue)?VaultHealth.Describe(issue):"Local checks only")+"\nLocal review only; no breach monitoring.";healthDetail.ForeColor=entry!=null&&health.ContainsKey(entry)&&health[entry]!=VaultIssue.None?Chrome.Color("#d9a657"):muted;
            bool emptyHealth=entry==null&&activeFilter=="health";
            var fields=editor.Controls.OfType<TableLayoutPanel>().FirstOrDefault();if(fields!=null)foreach(Control control in fields.Controls)control.Visible=!emptyHealth||control==fields.Controls[0]||control==healthDetail;
            favoriteButton.Visible=!emptyHealth;detailSubtitle.Text=emptyHealth?"Local password review":"Login  /  Personal vault";
            if(emptyHealth)healthDetail.Text="No local issues found.\nLocal checks only; breach monitoring is not included.";
            ApplyKind(emptyHealth);
            detailTitle.Text=emptyHealth?"Password health":entry==null?(editingSsh?"New SSH key":"New login"):entry.Strings.ReadSafe(PwDefs.TitleField);entryAvatar.Text=entry==null?"":detailTitle.Text;dirty=false;save.Enabled=false;remove.Enabled=entry!=null;historyButton.Enabled=entry!=null&&!editingSsh;loading=false;UpdateStrength();RefreshVaultStatus();
        }
        void SaveEntry() {
            try {editing=editingSsh?store.SaveSshKey(editing,title.Text,privateKey.Text,publicKey.Text,sshFileName,passphrase.Text,url.Text,notes.Text,pendingFavorite,tags.Text):store.SaveEntry(editing,title.Text,username.Text,password.Text,url.Text,notes.Text,pendingFavorite,tags.Text);healthDirty=true;dirty=false;RefreshEntries(editing);SetNotice("Saved to your encrypted vault");}
            catch(Exception error){Error(error);if(!store.IsOpen)LockVault();}
        }
        void DeleteEntry() {
            if(editing==null || MessageBox.Show(FindForm(),editingSsh?"Delete this SSH key? Copies already saved in your .ssh folder stay there. The encrypted automatic backup keeps the previous vault version.":"Delete this login? The encrypted automatic backup keeps the previous vault version.",editingSsh?"Delete SSH key":"Delete login",MessageBoxButtons.OKCancel,MessageBoxIcon.Warning)!=DialogResult.OK)return;
            try{store.Delete(editing);healthDirty=true;dirty=false;editing=null;RefreshEntries(null);SetNotice(editingSsh?"SSH key deleted":"Login deleted");}catch(Exception error){Error(error);}
        }
        void Backup() {
            using(var picker=new SaveFileDialog {Title="Save encrypted vault backup",Filter="Encrypted KeePass vault (*.kdbx)|*.kdbx",FileName="Passwords-backup-"+DateTime.Now.ToString("yyyy-MM-dd")+".kdbx",OverwritePrompt=true}) {
                if(picker.ShowDialog(FindForm())!=DialogResult.OK)return;
                try{store.Backup(picker.FileName);vaultOptions.LastBackupUtcTicks=DateTime.UtcNow.Ticks;SaveVaultOptions();SetNotice("Encrypted backup saved. Keep its master password safe.");}catch(Exception error){Error(error);}
            }
        }
        void ChangeMaster() {if(!DiscardChanges())return;LoadEntry(editing);changingMaster=true;RenderGate();master.Focus();}
        public static DataObject ProtectedClipboardData(string value) {
            var data=new DataObject();data.SetText(value,TextDataFormat.UnicodeText);
            // Microsoft-documented formats opt copied credentials out of
            // Windows clipboard history and cross-device cloud clipboard sync.
            data.SetData("ExcludeClipboardContentFromMonitorProcessing",false,new MemoryStream(new byte[4]));
            data.SetData("CanIncludeInClipboardHistory",false,new MemoryStream(new byte[4]));
            data.SetData("CanUploadToCloudClipboard",false,new MemoryStream(new byte[4]));return data;
        }
        void Copy(string value) {
            if(String.IsNullOrEmpty(value)){SetNotice("Nothing to copy");return;}
            try {Clipboard.SetDataObject(ProtectedClipboardData(value),true);using(var hash=SHA256.Create())clipboardFingerprint=hash.ComputeHash(System.Text.Encoding.UTF8.GetBytes(value));clipboardExpires=DateTime.UtcNow.AddSeconds(30);SetNotice("Copied  ·  Clipboard clears in 30 seconds if unchanged");}
            catch(System.Runtime.InteropServices.ExternalException){SetNotice("Clipboard is busy. Try copying again.");}
        }
        void ClearExpiredClipboard() {if(clipboardFingerprint!=null && DateTime.UtcNow>=clipboardExpires)ClearCopiedClipboard();}
        void ClearCopiedClipboard() {
            if(clipboardFingerprint==null)return;
            try {if(Clipboard.ContainsText()){using(var hash=SHA256.Create()){var current=hash.ComputeHash(System.Text.Encoding.UTF8.GetBytes(Clipboard.GetText()));if(current.SequenceEqual(clipboardFingerprint))Clipboard.Clear();Array.Clear(current,0,current.Length);}}}
            catch(System.Runtime.InteropServices.ExternalException) {return;}
            Array.Clear(clipboardFingerprint,0,clipboardFingerprint.Length);clipboardFingerprint=null;
        }
        public void LockVault() {
            if(IsDisposed)return;
            if(historyDialog!=null)historyDialog.Close();strength.Clear();
            ClearCopiedClipboard();store.Lock();editing=null;dirty=false;changingMaster=false;resetting=false;
            loading=true;list.Rows.Clear();hoveredRow=-1;search.Clear();activeFilter="all";activeTag="";health.Clear();healthDirty=true;pendingFavorite=false;UpdateFavorite();healthDetail.Text="";detailTitle.Text="New login";entryAvatar.Text="";entryCount.Text="All logins";foreach(var field in new[]{title,username,password,url,notes,tags,publicKey,privateKey,passphrase})field.Clear();sshFileName="";sshSummary.Text="";SetPrivateShown(false);reveal.Checked=false;loading=false;RenderGate();
        }
        public void FocusVault() {if(ContainsFocus)return;if(ActiveControl!=null && ActiveControl.Visible && ActiveControl.CanFocus && ActiveControl.Focus())return;if(gate.Visible)master.Focus();else search.Focus();}
        protected override void Dispose(bool disposing) {
            if(disposing){Microsoft.Win32.SystemEvents.SessionSwitch-=sessionHandler;securityTimer.Stop();securityTimer.Dispose();tips.Dispose();if(vaultMenu!=null)vaultMenu.Dispose();if(tagMenu!=null)tagMenu.Dispose();if(sortMenu!=null)sortMenu.Dispose();ClearCopiedClipboard();store.Dispose();}
            base.Dispose(disposing);
        }
    }
}
