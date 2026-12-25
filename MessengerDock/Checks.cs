using System;
using System.Collections.Generic;
using System.IO;
using System.Xml.Serialization;
using System.Drawing;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;
using MessengerDock;
using System.Windows.Automation;

// Runs against private, never-shown test windows. Does not attach to clients.
static class Checks {
    static object Field(object instance,string name) { return instance.GetType().GetField(name,BindingFlags.Instance|BindingFlags.NonPublic).GetValue(instance); }
    static void Call(object instance,string name,params object[] args) { instance.GetType().GetMethod(name,BindingFlags.Instance|BindingFlags.NonPublic).Invoke(instance,args); }
    static void Assert(bool value,string message) { if(!value) throw new Exception(message); }
    static bool ContainsSeparate(ToolStripItemCollection items) {
        foreach(ToolStripItem item in items) {
            if(item.Text.IndexOf("separat",StringComparison.OrdinalIgnoreCase)>=0) return true;
            var menu=item as ToolStripMenuItem;
            if(menu!=null && ContainsSeparate(menu.DropDownItems)) return true;
        }
        return false;
    }
    static void Materialize(Control control) { var handle=control.Handle; foreach(Control child in control.Controls) Materialize(child); }
    [STAThread] static void Main() {
        Native.SetProcessDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        using(var form=new DockForm(new Preferences {PasswordsEnabled=false,MailEnabled=false,T3Enabled=false,DonutEnabled=false,NotesEnabled=false,BlueDialEnabled=false,WebTabsEnabled=false,DiscordProfiles=new List<DiscordProfile>{DockForm.InstalledDiscord("Discord","Discord.exe","Personal"),DockForm.InstalledDiscord("DiscordPTB","DiscordPTB.exe","Work")}})) {
            var header=(HeaderWindow)Field(form,"header");
            try {
                var bar=(Panel)Field(form,"bar");
                var tabs=(List<TabButton>)Field(form,"tabs");
                var buttons=new[]{"minimize","maximize","close"}.Select(n=>(Control)Field(form,n)).ToArray();
                var profiles=(List<DiscordProfile>)Field(form,"profiles");
                Assert(tabs.Count==3,"Each client must have its own tab");
                Size[] expectedTabs=null; Size[] expectedButtons=null;
                var strip=(Panel)Field(form,"tabStrip"); var plus=(Control)Field(form,"addClient");
                float scale=(float)Field(form,"uiScale");
                foreach(int width in new[]{960,1080,1400,1920,3840}) {
                    expectedTabs=null; // narrow bars turn the last tabs into icons, so sizes are compared per width
                    foreach(int client in new[]{0,1,2,1}) {
                        form.GetType().GetField("selected",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(form,client);
                        if(client!=1) form.GetType().GetField("activeDiscord",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(form,client);
                        Call(form,"ApplyTheme"); Call(form,"UpdateChrome");
                        header.ClientSize=new Size(width,(int)Math.Round(32*scale)); Call(form,"LayoutChrome");
                        Assert(tabs[0].Text=="Personal" && tabs[0].AccessibleName=="Discord - Personal","Personal account label was replaced by selected account");
                        Assert(tabs[2].Text=="Work","Second Discord account has no named tab");
                        if(expectedTabs==null) expectedTabs=tabs.Select(t=>t.Size).ToArray(); if(expectedButtons==null) expectedButtons=buttons.Select(b=>b.Size).ToArray();
                        Assert(!((Control)Field(form,"tabOverflow")).Visible && tabs.Where(t=>t.Compact).All(t=>t.Width<tabs.Where(n=>!n.Compact).Select(n=>n.Width).DefaultIfEmpty(int.MaxValue).Min()),"Tabs that do not fit must become icons before a list arrow appears");
                        if(width>=1920) Assert(tabs.All(t=>!t.Compact),"Wide bars must show every name");
                        Assert(buttons.Select(b=>b.Size).SequenceEqual(expectedButtons),"Window control sizes changed");
                        Assert(buttons.Last().Right==bar.Width,"Close control lost its right anchor");
                        Assert(plus.Right<buttons[0].Left,"Plus overlaps window controls");
                        Assert(strip.Right<=plus.Left,"Tabs overlap plus button");
                        Assert(tabs[client].Left>=0 && tabs[client].Right<=strip.Width,"Selected account tab is clipped");
                        Assert(bar.Height==(int)Math.Round(32*scale),"Title bar did not shrink to 32 DIP");
                        int textWidth=TextRenderer.MeasureText(tabs[0].Text,tabs[0].Font,Size.Empty,TextFormatFlags.NoPadding|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix).Width;
                        Assert(tabs[0].Width-(int)Math.Round(61*scale)>=textWidth,"Personal is truncated");
                    }
                }
                // Reordering changes visual positions without changing client identities,
                // the active account, or widths. Hidden tabs retain their saved place.
                header.ClientSize=new Size(1920,(int)Math.Round(32*scale));
                Call(form,"LayoutChrome");
                var order=(List<int>)Field(form,"tabOrder");
                int originalSelected=(int)Field(form,"selected");
                var originalSizes=tabs.Select(t=>t.Size).ToArray();
                Call(form,"DragTab",0,strip.PointToScreen(new Point(tabs[2].Right-2,tabs[2].Top+5)));
                Assert(order.SequenceEqual(new[]{1,2,0}),"Dragging first tab to the end failed");
                Assert(tabs[1].Left>0,"Neighbor snapped into place before animation");
                int beforeSlide=tabs[1].Left; Call(form,"AdvanceTabAnimation");
                Assert(tabs[1].Left<beforeSlide && tabs[1].Left>0,"Neighbor did not ease toward its new position");
                for(int frame=0;frame<40;frame++) Call(form,"AdvanceTabAnimation");
                Assert(tabs[1].Left<tabs[2].Left && tabs[2].Left<tabs[0].Left,"Tab positions ignore reordered list");
                Assert((int)Field(form,"selected")==originalSelected,"Reordering switched the active client");
                Assert(tabs.Select(t=>t.Size).SequenceEqual(originalSizes),"Reordering changed tab widths");
                Call(form,"DragTab",0,strip.PointToScreen(new Point(0,5)));
                Assert(order.SequenceEqual(new[]{0,1,2}),"Dragging last tab to the start failed");
                for(int frame=0;frame<40;frame++) Call(form,"AdvanceTabAnimation");
                profiles[2].Closed=true;
                Call(form,"LayoutChrome");
                Call(form,"DragTab",0,strip.PointToScreen(new Point(tabs[1].Right-2,5)));
                Assert(order.SequenceEqual(new[]{1,0,2}),"Reordering lost or displaced the closed tab");
                profiles[2].Closed=false;
                order.Clear(); order.AddRange(new[]{0,1,2});
                Call(form,"EndTabDrag");
                Assert((bool)Field(form,"settlingTabs"),"Drop did not start settling animation");
                for(int frame=0;frame<40;frame++) Call(form,"AdvanceTabAnimation");
                Assert(!(bool)Field(form,"settlingTabs"),"Drop animation never completed");
                Call(form,"LayoutChrome");
                for(int i=0;i<8;i++) {
                    profiles.Add(DockForm.InstalledDiscord("DiscordTest"+i,"DiscordTest"+i+".exe","Account "+i));
                    ((List<string>)Field(form,"names")).Add("Discord");
                    ((List<SavedClient>)Field(form,"clients")).Add(null);
                    ((List<DateTime>)Field(form,"deadlines")).Add(DateTime.MinValue);
                    Call(form,"CreateClientTab",tabs.Count);
                }
                header.ClientSize=new Size(960,(int)Math.Round(32*scale));
                form.GetType().GetField("selected",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(form,tabs.Count-1);
                Call(form,"LayoutChrome");
                Assert(((Control)Field(form,"tabOverflow")).Bounds.Left>=strip.Right,"Overflow control overlaps tabs");
                Assert(tabs.Last().Left>=0 && tabs.Last().Right<=strip.Width,"Overflow failed to reveal selected tab");
                Assert(!bar.Controls.Cast<Control>().Any(c=>c is Label && c.Text!=""),"Drag glyph returned");
                Call(form,"BuildAddMenu");
                Assert(((ContextMenuStrip)Field(form,"addMenu")).Items.Count>0,"Plus has no add-client actions");
                Assert(!ContainsSeparate(((ContextMenuStrip)Field(form,"menu")).Items),"Open separately is still present");
                // Closing an inactive or selected tab keeps identities stable and
                // selects a surviving client; no user processes are attached here.
                form.GetType().GetField("selected",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(form,2);
                Call(form,"CloseClient",2,false);
                Assert((int)Field(form,"selected")!=2,"Closing the active tab did not choose a surviving client");
                Assert(profiles[2].Closed,"Closed PTB tab was not remembered");
                Call(form,"BuildAddMenu");
                var plusMenu=(ContextMenuStrip)Field(form,"addMenu");
                Assert(plusMenu.Items[0].Text=="New Discord account...","New-account action is not first");
                Assert(!plusMenu.Items.Cast<ToolStripItem>().Any(i=>i.Text.Contains("Work")||i.Text.Contains("installed")),"Legacy Discord installation returned to the account menu");
                profiles[2].InstanceId=Guid.NewGuid().ToString("N");Call(form,"BuildAddMenu");
                Assert(plusMenu.Items.Cast<ToolStripItem>().Count(i=>i.Text=="Reopen Discord - Work")==1,"Saved isolated account is missing or duplicated");
                for(int i=0;i<tabs.Count;i++) Call(form,"CloseClient",i,false);
                Assert((bool)form.GetType().GetMethod("IsClientClosed",BindingFlags.Instance|BindingFlags.NonPublic).Invoke(form,new object[]{1}),"Telegram cannot be closed");
                profiles[0].Closed=false;
                form.GetType().GetField("selected",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(form,0);
                Call(form,"LayoutChrome");
                Assert(tabs[0].Left>=0,"Reopened first tab stayed scrolled out of view");
                using(var fakeClient=new Form()) {
                    var saved=new SavedClient {Handle=fakeClient.Handle.ToInt64()};
                    var attached=(List<SavedClient>)Field(form,"clients"); attached[0]=saved;
                    int geometryChanges=0;
                    fakeClient.LocationChanged+=(s,e)=>geometryChanges++; fakeClient.SizeChanged+=(s,e)=>geometryChanges++;
                    Call(form,"FitClient",0,true); geometryChanges=0;
                    Call(form,"FitClient",0,false); Call(form,"FitClient",0,false);
                    Assert(geometryChanges==0,"An already-fitted native client moves/resizes again during tab switches");
                    attached[0]=null;
                }
                long style=Native.GetStyle(form.Handle,-16).ToInt64();
                Assert((style&0x000f0000)==0x000f0000,"Windows resize or maximize styles missing for Snap");
                Assert((style&0x00c00000)==0,"Stock caption frame can return around the vault");
                Native.SetWindowPos(form.Handle,IntPtr.Zero,0,0,0,0,0x0037);
                Native.Rect outer,clientRect; Native.GetWindowRect(form.Handle,out outer); Native.GetClientRect(form.Handle,out clientRect);
                Assert(outer.Right-outer.Left==clientRect.Right && outer.Bottom-outer.Top==clientRect.Bottom,"Stock frame/title bar is visible");
                Native.SendMessage(form.Handle,0x0231,IntPtr.Zero,IntPtr.Zero);
                Assert((bool)Field(form,"movingWindow"),"Move loop did not suppress client focus");
                Native.SendMessage(form.Handle,0x0232,IntPtr.Zero,IntPtr.Zero);
                Assert(!(bool)Field(form,"movingWindow"),"Move loop suppression did not clear");
            } finally { header.Dispose(); }
        }
        foreach(string nativeCommand in new[]{"Go back","Go forward"}) {
            var filters=((AndCondition)DockForm.DiscordControlCondition(12345,nativeCommand)).GetConditions().Cast<PropertyCondition>().ToArray();
            Assert(filters.Any(c=>c.Property==AutomationElement.ProcessIdProperty && (int)c.Value==12345),"Native command can match a dock header button from another process");
            Assert(filters.Any(c=>c.Property==AutomationElement.NameProperty && (string)c.Value==nativeCommand),"Native command name filter missing");
            Assert(filters.Any(c=>c.Property==AutomationElement.ControlTypeProperty && (int)c.Value==ControlType.Button.Id),"Native command button filter missing");
        }
        foreach(int target in new[]{-400,0,400}) {
            int position=23;
            for(int frame=0;frame<50;frame++) {
                int next=DockForm.EaseTabPosition(position,target);
                Assert(Math.Abs(next-target)<=Math.Abs(position-target),"Tab animation overshot its target"); position=next;
            }
            Assert(position==target,"Tab animation did not settle exactly");
        }
        Assert(DockForm.NormalizeTabOrder(new[]{2,2,-1,7,0},4).SequenceEqual(new[]{2,0,1,3}),"Saved order normalization failed");
        Assert(DockForm.NormalizeTabOrder(null,3).SequenceEqual(new[]{0,1,2}),"Older preferences lost default tab order");
        var reordered=new[]{3,0,2,1};
        Assert(DockForm.TabForShortcut(0,reordered,0)==3,"Number shortcut ignores rearranged order");
        Assert(DockForm.TabForShortcut(0,reordered,-1)==2,"Cycling ignores rearranged order");
        var orderSerializer=new XmlSerializer(typeof(Preferences));
        using(var orderStream=new MemoryStream()) {
            orderSerializer.Serialize(orderStream,new Preferences {TabOrder=reordered.ToList()}); orderStream.Position=0;
            Assert(((Preferences)orderSerializer.Deserialize(orderStream)).TabOrder.SequenceEqual(reordered),"Tab order did not survive saved preferences round trip");
        }
        var visibleTabs=new[]{0,1,3,5};
        Assert(DockForm.TabForShortcut(0,visibleTabs,2)==3,"Ctrl+3 did not select the third visible tab");
        Assert(DockForm.TabForShortcut(5,visibleTabs,-1)==0,"Next tab did not wrap");
        Assert(DockForm.TabForShortcut(0,visibleTabs,-2)==5,"Previous tab did not wrap");
        Assert(DockForm.TabForShortcut(1,visibleTabs,-1)==3,"Closed tab was not skipped");
        Assert(DockForm.TabForShortcut(1,visibleTabs,8)==-1,"Missing numbered tab was not ignored");
        Assert(DockForm.TabForShortcut(0,new int[0],-1)==-1,"All-closed tab shortcut failed");
        Assert(DockForm.IsOverlayWindow(0x082800A8),"Phoenix's hidden overlay window can be docked as its app window");
        Assert(!DockForm.IsOverlayWindow(0x00240100) && !DockForm.IsOverlayWindow(0x00200000) && !DockForm.IsOverlayWindow(0x80),"An app's main window is taken for an overlay");
        using(var minimized=new Form{StartPosition=FormStartPosition.Manual,Bounds=new Rectangle(100,100,900,700),WindowState=FormWindowState.Minimized,ShowInTaskbar=false}) {
            var h=minimized.Handle; Native.Rect restored;
            Assert(Native.IsIconic(h),"Test window did not start minimized");
            Assert(DockForm.RestoredRect(h,out restored) && restored.Right-restored.Left>400 && restored.Bottom-restored.Top>300,"A minimized app window is too small to dock (Phoenix after a crash restart)");
        }
        var shortcut=new TabShortcutState(); int command;
        Assert(!shortcut.Handle(0xa2,true,false,out command),"Ctrl modifier was consumed");
        Assert(!shortcut.Handle(9,true,false,out command),"Other application's Ctrl+Tab was consumed");
        Assert(shortcut.Handle(9,true,true,out command) && command==-1,"Ctrl+Tab not handled inside dock");
        Assert(shortcut.Handle(9,false,false,out command),"Handled key release leaked after foreground changed");
        shortcut.Handle(0xa0,true,true,out command);
        Assert(shortcut.Handle(9,true,true,out command) && command==-2,"Ctrl+Shift+Tab not handled");
        shortcut.Handle(9,false,true,out command); shortcut.Handle(0xa0,false,true,out command);
        Assert(shortcut.Handle(0x33,true,true,out command) && command==2,"Ctrl+3 did not resolve to tab ordinal");
        shortcut.Handle(0x33,false,true,out command); shortcut.Handle(0xa4,true,true,out command);
        Assert(!shortcut.Handle(9,true,true,out command),"Ctrl+Alt+Tab was consumed");
        shortcut.Handle(0xa4,false,true,out command); shortcut.Handle(0xa2,false,true,out command);
        Assert(!shortcut.Handle(9,true,true,out command),"Plain Tab was consumed");
        var hostFocus=new IntPtr(1); var headerFocus=new IntPtr(2); var nativeFocus=new IntPtr(3); var oldClientFocus=new IntPtr(4); var popupFocus=new IntPtr(5); var otherAppFocus=new IntPtr(6);
        var clientFocusWindows=new[]{nativeFocus,oldClientFocus};
        foreach(bool explicitSwitch in new[]{false,true}) {
            Assert(!DockForm.ShouldTransferFocus(nativeFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,explicitSwitch),"Active native input is being refocused");
            Assert(!DockForm.ShouldTransferFocus(popupFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,explicitSwitch),"Native popup loses focus");
            Assert(!DockForm.ShouldTransferFocus(otherAppFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,explicitSwitch),"Unrelated application's text field loses focus");
        }
        Assert(!DockForm.ShouldTransferFocus(hostFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,false),"Idle host activation transfers keyboard focus");
        Assert(DockForm.ShouldTransferFocus(headerFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,true),"Deliberate tab click cannot transfer focus");
        Assert(!DockForm.ShouldTransferFocus(oldClientFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,false),"Delayed timer unexpectedly switches native focus");
        Assert(DockForm.ShouldTransferFocus(oldClientFocus,hostFocus,headerFocus,nativeFocus,clientFocusWindows,true),"Explicit tab switch cannot transfer focus");
        var nativeBounds=new Rectangle(100,200,1800,1100);
        Assert(DockForm.HeaderHeightFromButtons(nativeBounds,new[]{new Rectangle(1680,200,72,72),new Rectangle(1752,200,72,72)},144)==48,"Regular Discord toolbar height is incorrect");
        Assert(DockForm.HeaderHeightFromButtons(nativeBounds,new[]{new Rectangle(1680,200,48,48),new Rectangle(1728,200,48,48)},144)==32,"Canary's compact toolbar is cropped as regular Discord");
        Assert(DockForm.HeaderHeightFromButtons(nativeBounds,new[]{new Rectangle(1680,300,48,48),new Rectangle(1728,300,48,48)},144)==0,"Body buttons were mistaken for title bar controls");
        var stable=DockForm.InstalledDiscord("Discord","Discord.exe","Personal");
        var ptb=DockForm.InstalledDiscord("DiscordPTB","DiscordPTB.exe","Work");
        Assert(DockForm.DiscordLabel(stable)=="Discord - Personal","Rename label format is incorrect");
        Assert(DockForm.DiscordLabel(new DiscordProfile())=="Discord","Empty rename leaves dangling punctuation");
        Assert(!DockForm.SameClient(stable,ptb),"Distinct installed clients collapsed into one account");
        Assert(DockForm.MatchesProfile(stable,Path.Combine(stable.Folder,"app-1.0.9999","Discord.exe")),"Updated Discord executable no longer matches its saved profile");
        Assert(!DockForm.MatchesProfile(stable,Path.Combine(stable.Folder+"Other","Discord.exe")),"Client folder prefix matched an unrelated installation");
        Assert(!DockForm.MatchesProfile(stable,Path.Combine(ptb.Folder,"DiscordPTB.exe")),"Stable Discord attached to PTB session");
        var isolatedA=DockForm.InstalledDiscord("Discord","Discord.exe","Account A");isolatedA.InstanceId=Guid.NewGuid().ToString("N");
        var isolatedB=DockForm.InstalledDiscord("Discord","Discord.exe","Account B");isolatedB.InstanceId=Guid.NewGuid().ToString("N");
        Assert(!DockForm.SameClient(stable,isolatedA)&&!DockForm.SameClient(isolatedA,isolatedB),"Isolated accounts collapse into another installation/account");
        Assert(DockForm.SameClient(isolatedA,new DiscordProfile {InstanceId=isolatedA.InstanceId}),"Renaming/reopening loses isolated account identity");
        Assert(DockForm.IsolatedDataRoot(isolatedA)!=DockForm.IsolatedDataRoot(isolatedB),"Accounts share a data root");
        bool invalidProfile=false;try{DockForm.IsolatedDataRoot(new DiscordProfile {InstanceId="../outside"});}catch(ArgumentException){invalidProfile=true;}
        Assert(invalidProfile,"Profile ID can escape the account data directory");
        Assert(!DockForm.IsIsolatedProcess(isolatedA,System.Diagnostics.Process.GetCurrentProcess().Id),"Account can attach to an untracked process");
        string versionRoot=Path.Combine(Path.GetTempPath(),"MessengerDock-versions-"+Guid.NewGuid().ToString("N"));
        try {
            foreach(string version in new[]{"1.0.9","1.0.10"}){string directory=Path.Combine(versionRoot,"app-"+version);Directory.CreateDirectory(directory);File.WriteAllText(Path.Combine(directory,"Discord.exe"),"");}
            isolatedA.Folder=versionRoot;
            var phoenix=DockForm.UsePhoenix(new DiscordProfile {Name="Work",InstanceId="0123456789abcdef0123456789abcdef"});
            var phoenixB=DockForm.UsePhoenix(new DiscordProfile {Name="Home",InstanceId="fedcba9876543210fedcba9876543210"});
            Assert(phoenix.Phoenix && DockForm.DiscordLabel(phoenix)=="Discord - Work" && phoenix.Folder!=phoenixB.Folder && phoenix.DataFolder!=phoenixB.DataFolder,"Phoenix accounts share an app copy or data folder");
            // A Serein account tab keeps its identity; the shared Serein tab becomes the main install.
            var oldAccount=DockForm.MigrateSerein(new DiscordProfile {Name="MH",Serein=true,InstanceId=phoenix.InstanceId,Accent="#123456",Pinned=true});
            var oldMain=DockForm.MigrateSerein(new DiscordProfile {Name="REAL LIFE",Serein=true,Folder="C:\\old\\Serein",Executable="C:\\old\\Serein\\serein.exe",Closed=true});
            Assert(oldAccount.Phoenix && !oldAccount.Serein && oldAccount.Name=="MH" && oldAccount.Accent=="#123456" && oldAccount.Pinned && oldAccount.Folder==phoenix.Folder,"A Serein account tab loses its identity when moved to Phoenix");
            Assert(oldMain.Phoenix && !oldMain.Serein && oldMain.Name=="REAL LIFE" && oldMain.Closed && String.IsNullOrEmpty(oldMain.InstanceId) && oldMain.Folder==DockForm.PhoenixApp,"The shared Serein tab does not become the main Phoenix install");
            // A tab saved under a renamed Windows profile follows its app to the current one.
            var movedMail=DockForm.InstalledMail();string mailFolder=movedMail.Folder,mailUpdater=movedMail.Updater,oldLocal="C:\\Users\\no-such-profile\\AppData\\Local\\";
            movedMail.Folder=oldLocal+"Mailspring";movedMail.Updater=oldLocal+"Mailspring\\Update.exe";
            Assert(!DockForm.MatchesProfile(movedMail,Path.Combine(mailFolder,"app-2.0.2","mailspring.exe")),"The stale mail profile already matches, so this check proves nothing");
            DockForm.RehomeProfile(movedMail);
            Assert(movedMail.Mail && movedMail.Folder==mailFolder && movedMail.Updater==mailUpdater && movedMail.Executable=="mailspring.exe" && DockForm.MatchesProfile(movedMail,Path.Combine(mailFolder,"app-2.0.2","mailspring.exe")),"A mail tab saved under an old Windows profile does not find Mailspring");
            var elsewhere=DockForm.RehomeProfile(new DiscordProfile {Folder="C:\\no-such-folder\\Discord",Executable="Discord.exe"});
            Assert(elsewhere.Folder=="C:\\no-such-folder\\Discord" && DockForm.RehomeProfile(null)==null,"A tab outside a user profile was moved");
            // Fake install: an account gets a hard-linked copy, refreshed when the main install changes.
            string phoenixRoot=Path.Combine(versionRoot,"phoenix-check"),mainApp=Path.Combine(phoenixRoot,"main"),launcher=Path.Combine(phoenixRoot,"sunbird.exe"),accountLauncher=Path.Combine(phoenixRoot,"dock","phoenix-inject.exe"),loader=Path.Combine(phoenixRoot,"phoenix.dll");
            Directory.CreateDirectory(Path.Combine(mainApp,"modules"));File.WriteAllText(Path.Combine(mainApp,"Discord.exe"),"v1");File.WriteAllText(Path.Combine(mainApp,"modules","m.dll"),"m");File.WriteAllText(Path.Combine(mainApp,"gone.txt"),"x");
            phoenix.Folder=Path.Combine(phoenixRoot,"a","app");phoenix.DataFolder=Path.Combine(phoenixRoot,"a","data");
            var plain=DockForm.PhoenixStartInfo(phoenix,mainApp,launcher,accountLauncher,loader);
            Assert(plain.FileName==Path.Combine(phoenix.Folder,"Discord.exe") && plain.Arguments.Contains("--multi-instance") && File.ReadAllText(Path.Combine(phoenix.Folder,"modules","m.dll"))=="m","Phoenix account does not start its own app copy without Sunbird");
            Assert(plain.EnvironmentVariables["LIBDISCORD_DATA_DIR"]==phoenix.DataFolder && plain.EnvironmentVariables["SUNBIRD_DISCORD"]==phoenix.Folder && plain.EnvironmentVariables["PHOENIX_HOME"]==Path.Combine(phoenix.DataFolder,"sunbird") && !plain.UseShellExecute,"Phoenix account shares the main data folder");            Directory.CreateDirectory(Path.GetDirectoryName(accountLauncher));File.WriteAllText(accountLauncher,"inject");File.WriteAllText(loader,"MZ");File.WriteAllText(launcher,"SUNBIRD_CHANNELSUNBIRD_SITE");
            var injected=DockForm.PhoenixStartInfo(phoenix,mainApp,launcher,accountLauncher,loader);
            Assert(injected.FileName==accountLauncher && injected.Arguments.StartsWith("\""+loader+"\" -- --multi-instance"),"A released launcher that cannot take an install is used for an account");
            File.WriteAllText(launcher,"SUNBIRD_CHANNELSUNBIRD_DISCORDSUNBIRD_SITE");
            var released=DockForm.PhoenixStartInfo(phoenix,mainApp,launcher,accountLauncher,loader);
            Assert(released.FileName==launcher && released.Arguments.StartsWith("-- --multi-instance"),"A launcher that reads SUNBIRD_DISCORD is not used for accounts");
            File.Delete(Path.Combine(mainApp,"gone.txt"));File.WriteAllText(Path.Combine(mainApp,"Discord.exe"),"v2 newer");
            DockForm.PhoenixStartInfo(phoenix,mainApp,launcher,accountLauncher,loader);
            Assert(File.ReadAllText(Path.Combine(phoenix.Folder,"Discord.exe"))=="v2 newer" && !File.Exists(Path.Combine(phoenix.Folder,"gone.txt")),"A Phoenix update does not reach the account's copy");
            var main=DockForm.InstalledPhoenix("");main.Folder=mainApp;
            var mainLaunch=DockForm.PhoenixStartInfo(main,mainApp,launcher,accountLauncher,loader);
            Assert(mainLaunch.FileName==launcher && mainLaunch.Arguments=="" && !mainLaunch.EnvironmentVariables.ContainsKey("LIBDISCORD_DATA_DIR"),"The main Phoenix tab does not start through Sunbird with Phoenix's own data");
            // T3 colours: every Sunbird home gets the theme and plugin, but a choice made there is kept.
            string look=Path.Combine(phoenixRoot,"look"),mainHome=Path.Combine(phoenixRoot,"main-home"),accountHome=Path.Combine(phoenix.DataFolder,"sunbird");
            Directory.CreateDirectory(look);File.WriteAllText(Path.Combine(look,DockForm.PhoenixThemeFile),":root{--accent:#d97757}");File.WriteAllText(Path.Combine(look,"desktop-themes.wasm"),"wasm");
            File.WriteAllText(Path.Combine(look,"plugins.json"),"{\"enabled\":[\"desktop-themes\"]}");
            DockForm.PhoenixStartInfo(phoenix,mainApp,launcher,accountLauncher,loader,mainHome,look);DockForm.PhoenixStartInfo(main,mainApp,launcher,accountLauncher,loader,mainHome,look);
            foreach(string home in new[]{accountHome,mainHome})
                Assert(File.ReadAllText(Path.Combine(home,"themes",DockForm.PhoenixThemeFile)).Contains("#d97757") && File.ReadAllText(Path.Combine(home,"themes.json")).Contains(DockForm.PhoenixThemeFile) && File.Exists(Path.Combine(home,"plugins","desktop-themes.wasm")) && File.ReadAllText(Path.Combine(home,"plugins.json")).Contains("\"enabled\":[\"desktop-themes\"]"),"A Discord tab does not get T3's colours: "+home);
            // A plugin added to the bundle later reaches homes that were already seeded, with its settings.
            File.WriteAllText(Path.Combine(look,"no-ads.wasm"),"wasm");File.WriteAllText(Path.Combine(look,"plugins.json"),"{\"enabled\":[\"desktop-themes\",\"no-ads\"],\"settings\":{\"no-ads\":{\"gift\":false}}}");
            DockForm.PhoenixStartInfo(main,mainApp,launcher,accountLauncher,loader,mainHome,look);
            string mainChoices=File.ReadAllText(Path.Combine(mainHome,"plugins.json"));
            Assert(File.Exists(Path.Combine(mainHome,"plugins","no-ads.wasm")) && mainChoices.Contains("\"enabled\":[\"desktop-themes\",\"no-ads\"]") && mainChoices.Contains("\"no-ads\":{\"gift\":false}"),"A newly bundled plugin does not reach a Discord tab: "+mainChoices);
            File.WriteAllText(Path.Combine(accountHome,"themes.json"),"{\"active\":\"mine.theme.css\"}");File.WriteAllText(Path.Combine(accountHome,"plugins.json"),"{\"disabled\":[\"desktop-themes\"]}");File.WriteAllText(Path.Combine(look,DockForm.PhoenixThemeFile),":root{--accent:#123456}");
            DockForm.PhoenixStartInfo(phoenix,mainApp,launcher,accountLauncher,loader,mainHome,look);
            File.WriteAllText(Path.Combine(mainHome,"plugins.json"),"{\"enabled\":[\"desktop-themes\"],\"disabled\":[\"no-ads\"]}");DockForm.PhoenixStartInfo(main,mainApp,launcher,accountLauncher,loader,mainHome,look);
            Assert(File.ReadAllText(Path.Combine(mainHome,"plugins.json"))=="{\"enabled\":[\"desktop-themes\"],\"disabled\":[\"no-ads\"]}","A plugin turned off in Sunbird is turned back on");
            Assert(File.ReadAllText(Path.Combine(accountHome,"themes.json")).Contains("mine") && File.ReadAllText(Path.Combine(accountHome,"plugins.json")).Contains("disabled") &&File.ReadAllText(Path.Combine(accountHome,"themes",DockForm.PhoenixThemeFile)).Contains("#123456"),"Seeding T3's colours overrides a theme choice or misses a theme update");
            Assert(DockForm.MatchesProfile(phoenix,Path.Combine(phoenix.Folder,"Discord.exe")) && !DockForm.MatchesProfile(phoenix,Path.Combine(mainApp,"Discord.exe")),"Phoenix account tab matches the main install's process");
            string junction=Path.Combine(phoenixRoot,"via-junction");
            using(var mklink=System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("cmd.exe","/c mklink /J \""+junction+"\" \""+Path.Combine(phoenixRoot,"a")+"\"") {UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true})) mklink.WaitForExit();
            Assert(DockForm.MatchesProfile(phoenix,Path.Combine(junction,"app","Discord.exe")) && !DockForm.MatchesProfile(phoenix,Path.Combine(junction,"data","Discord.exe")),"A Phoenix started through a junction is not recognised as its account");
            Directory.Delete(junction);
            // Clicks that arrive while the launcher is still starting Discord must not start a second copy.
            int starts=0;System.Diagnostics.Process fakeLauncher=null;
            Func<System.Diagnostics.Process> startFake=()=>{starts++;return fakeLauncher=System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("ping.exe","-n 60 127.0.0.1") {UseShellExecute=false,CreateNoWindow=true});};
            try {
                Assert(DockForm.LaunchPhoenixOnce(phoenix,startFake) && !DockForm.LaunchPhoenixOnce(phoenix,startFake) && starts==1,"A second click starts a second copy of a Discord account");
                DockForm.ForgetPhoenixLaunch(phoenix);
                Assert(!DockForm.LaunchPhoenixOnce(phoenix,startFake) && starts==1,"A restart during a launch starts a second copy");
                int running=fakeLauncher.Id;fakeLauncher.Kill();fakeLauncher.WaitForExit();
                Assert(!DockForm.LaunchPhoenixOnce(phoenix,startFake) && starts==1,"A launcher that hands over to an update is started twice");
                DockForm.ForgetPhoenixLaunch(phoenix);
                Assert(DockForm.LaunchPhoenixOnce(phoenix,startFake) && starts==2 && fakeLauncher.Id!=running,"An account that was stopped cannot be started again");
            } finally { if(fakeLauncher!=null && !fakeLauncher.HasExited) fakeLauncher.Kill(); }
            Assert(DockForm.LaunchPending(true,TimeSpan.FromSeconds(59)) && !DockForm.LaunchPending(true,TimeSpan.FromSeconds(61)) && !DockForm.LaunchPending(false,TimeSpan.FromSeconds(11)),"A stuck or failed launch blocks Retry for good");
            var launch=DockForm.IsolatedStartInfo(isolatedA);
            Assert(launch.FileName==Path.Combine(versionRoot,"app-1.0.10","Discord.exe"),"Isolated account launches a stale version");
            Assert(!launch.UseShellExecute && launch.Arguments=="--multi-instance --disable-gpu-compositing --user-data-dir=\""+Path.Combine(DockForm.IsolatedDataRoot(isolatedA),"discord")+"\"","Isolated launcher lost its environment or instance flag");
            Assert(launch.EnvironmentVariables["DISCORD_USER_DATA_DIR"]==DockForm.IsolatedDataRoot(isolatedA),"Isolated launcher shares the regular Discord login folder");
            Assert(launch.EnvironmentVariables["VENCORD_USER_DATA_DIR"]==Path.Combine(DockForm.IsolatedDataRoot(isolatedA),"VencordData"),"Vencord settings leak between isolated accounts");
            Assert(Environment.GetEnvironmentVariable("DISCORD_USER_DATA_DIR")!=DockForm.IsolatedDataRoot(isolatedA),"Launcher changes the parent process environment");
            string freshDirectory=Path.Combine(versionRoot,"fresh-account");
            DockForm.InitializeDiscordData(freshDirectory);
            string settingsFile=Path.Combine(freshDirectory,"settings.json");
            string seeded=File.ReadAllText(settingsFile);
            Assert(!seeded.Contains("WEBAPP_PATH") && seeded.Contains("https://discord.com"),"New account overrides the native desktop startup route");
            File.WriteAllText(settingsFile,"existing-account-settings");
            DockForm.InitializeDiscordData(freshDirectory);
            Assert(File.ReadAllText(settingsFile)=="existing-account-settings","Reopening an account overwrote existing settings");
            string existingDirectory=Path.Combine(versionRoot,"existing-account");Directory.CreateDirectory(existingDirectory);
            DockForm.InitializeDiscordData(existingDirectory);
            Assert(!File.Exists(Path.Combine(existingDirectory,"settings.json")),"Existing profile was changed during initialization");
        }finally{if(Directory.Exists(versionRoot))Directory.Delete(versionRoot,true);}
        ptb.Closed=true;ptb.InstanceId=isolatedB.InstanceId;ptb.InstanceProcessId=1234;ptb.InstanceProcessStartUtcTicks=5678;
        var serializer=new XmlSerializer(typeof(Preferences));
        using(var stream=new MemoryStream()) {
            serializer.Serialize(stream,new Preferences {ActiveDiscord=2,Selected=2,TelegramClosed=true,DiscordProfiles=new List<DiscordProfile>{stable,ptb}});
            stream.Position=0;
            var saved=(Preferences)serializer.Deserialize(stream);
            Assert(saved.TelegramClosed && saved.ActiveDiscord==2 && saved.Selected==2 && saved.DiscordProfiles[1].Name=="Work" && saved.DiscordProfiles[1].Closed,"Account selection and tab names did not round-trip");
            Assert(saved.DiscordProfiles[1].InstanceId==isolatedB.InstanceId && saved.DiscordProfiles[1].InstanceProcessId==1234 && saved.DiscordProfiles[1].InstanceProcessStartUtcTicks==5678,"Isolated account identity/process ownership did not persist");
        }
        using(var webDock=new DockForm(new Preferences {PasswordsEnabled=false,MailEnabled=false,T3Enabled=false,DonutEnabled=false,NotesEnabled=false,BlueDialEnabled=false,DiscordProfiles=new List<DiscordProfile>{DockForm.InstalledDiscord("Discord","Discord.exe","Personal")}})) {
            var webTabs=(List<TabButton>)Field(webDock,"tabs");
            var panes=(Dictionary<int,WebPane>)Field(webDock,"webPanes");
            Assert(webTabs.Count==2+WebSites.All.Length && panes.Count==WebSites.All.Length,"Each site needs one tab and one page");
            Assert(WebSites.All.Select((s,i)=>webTabs[2+i].Text==s.Name && webTabs[2+i].Web==s && panes[2+i].Page==s).All(x=>x),"Site tabs mislabeled");
            Assert(new[]{"Noosphere","Orbisphere","VPN","Relays"}.SequenceEqual(WebSites.All.Select(s=>s.Name)) && WebSites.All.All(s=>s.Url.StartsWith("https://") && s.Host.EndsWith(".spherein.space")),"Site list changed");
            Assert(panes.Values.All(p=>!p.Started),"A site page started before its tab was opened");
            // A long account name is cut with "..." before any tab turns into an icon; icons only once every name is short.
            var webProfiles=(List<DiscordProfile>)Field(webDock,"profiles"); webProfiles[0].Name="A very long account name that will not fit";
            Call(webDock,"UpdateChrome");
            Assert(webTabs[0].Text=="A very long account name that will not fit","Discord tab still carries the Discord prefix");
            var webHeader=(HeaderWindow)Field(webDock,"header"); float webScale=(float)Field(webDock,"uiScale");
            Func<string,int> fullWidth=t=>Math.Max((int)Math.Round(94*webScale),Math.Min((int)Math.Round(360*webScale),TextRenderer.MeasureText(t,webTabs[0].Font,Size.Empty,TextFormatFlags.NoPadding|TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix).Width+(int)Math.Round(66*webScale)));
            bool sawCut=false, sawIcons=false;
            for(int w=1400;w>=300;w-=20) {
                webHeader.ClientSize=new Size(w,(int)Math.Round(32*webScale)); Call(webDock,"LayoutChrome");
                var named=webTabs.Where(t=>t.Visible && !t.Compact).ToList();
                if(webTabs.Any(t=>t.Compact)) { sawIcons=true; Assert(named.All(t=>t.Width<=(int)Math.Round(100*webScale)),"Tabs became icons while other names still had room to shorten"); }
                else if(webTabs[0].Width<fullWidth(webTabs[0].Text)) sawCut=true;
            }
            Assert(sawCut && sawIcons,"Narrowing the bar never cut a name or never reached icons");
        }
        using(var mailDock=new DockForm(new Preferences {PasswordsEnabled=false,NotesEnabled=false,T3Enabled=false,DonutEnabled=false,WebTabsEnabled=false,DiscordProfiles=new List<DiscordProfile>{DockForm.InstalledDiscord("Discord","Discord.exe","Personal")}})) {
            var mailTabs=(List<TabButton>)Field(mailDock,"tabs");
            var mailProfiles=(List<DiscordProfile>)Field(mailDock,"profiles");
            Assert(mailTabs.Count==4 && mailTabs[2].Text=="Mail" && mailTabs[2].Mail && !mailTabs[0].Mail && !mailTabs[1].Mail,"Mail tab missing or mislabeled");
            Assert(mailTabs[3].BlueDial && mailTabs[3].Text=="Phone" && mailTabs[3].AccessibleName=="Phone" && mailProfiles[3].BlueDial,"Phone tab missing or inserted ahead of an existing tab");
            var t3=DockForm.InstalledT3();
            Assert(t3.T3 && t3.Name==DockForm.T3Name && DockForm.MatchesProfile(t3,t3.Executable) && !DockForm.MatchesProfile(t3,Path.Combine(t3.Folder,"resources","resource-monitor","t3-resource-monitor.exe")),"T3 Code tab matches the wrong executable");
            Assert(mailProfiles[2].Mail && mailProfiles[2].Executable=="mailspring.exe" && mailProfiles[2].Folder.EndsWith("Mailspring",StringComparison.OrdinalIgnoreCase),"Mail tab does not target Mailspring");
            var isDiscord=mailDock.GetType().GetMethod("IsDiscordClient",BindingFlags.Instance|BindingFlags.NonPublic);
            Assert(!(bool)isDiscord.Invoke(mailDock,new object[]{2}) && (bool)isDiscord.Invoke(mailDock,new object[]{0}),"Mail tab is treated as a Discord account");
            Assert(!(bool)isDiscord.Invoke(mailDock,new object[]{3}),"BlueDial is treated as a Discord account");
            Assert(DockForm.MatchesProfile(mailProfiles[2],Path.Combine(mailProfiles[2].Folder,"app-1.26.2","mailspring.exe")) && !DockForm.MatchesProfile(mailProfiles[2],Path.Combine(mailProfiles[0].Folder,"app-1.0.0","Discord.exe")),"Mail window discovery matches the wrong executable");
            using(var stream=new MemoryStream()) {
                mailProfiles[3].Name="BlueDial"; // Previously saved display name.
                mailProfiles[3].Closed=true;
                serializer.Serialize(stream,new Preferences {T3Enabled=false,DonutEnabled=false,WebTabsEnabled=false,DiscordProfiles=mailProfiles.Where(p=>p!=null).ToList(),TabOrder=new List<int>{0,3,2,1}}); stream.Position=0;
                var restored=(Preferences)serializer.Deserialize(stream);
                Assert(restored.MailEnabled && restored.DiscordProfiles.Count(p=>p.Mail)==1,"Mail tab did not round-trip");
                using(var reopened=new DockForm(restored)) {
                    var restoredProfiles=(List<DiscordProfile>)Field(reopened,"profiles");
                    Assert(restoredProfiles.Count(p=>p!=null && p.Mail)==1,"Mail tab was duplicated on restart");
                    Assert(restoredProfiles.Count(p=>p!=null && p.BlueDial)==1 && restoredProfiles[3].Name=="Phone" && restoredProfiles[3].Closed,"Legacy phone tab was duplicated, reopened or lost its label");
                    var reopenedTabs=(List<TabButton>)Field(reopened,"tabs");
                    Assert(reopenedTabs[3].Text=="Phone" && ((List<int>)Field(reopened,"tabOrder")).Take(4).SequenceEqual(new[]{0,3,2,1}),"Renaming the saved phone tab changed its order");
                }
            }
        }
        // Donut (the EVE fleet launcher) docks only its main window: never its site window, never another app,
        // and the pre-rename sphere-launcher.exe from the same folder counts as Donut until it is swapped out.
        var donut=DockForm.InstalledDonut();
        Assert(donut.Donut && donut.Name==DockForm.DonutName && donut.Executable.EndsWith(Path.Combine("launcher-rs","target","release","donut.exe"),StringComparison.OrdinalIgnoreCase),"Donut tab targets the wrong executable");
        Assert(DockForm.IsDonutWindow(donut,donut.Executable,"Donut"),"Donut's main window is not docked");
        Assert(!DockForm.IsDonutWindow(donut,donut.Executable,"Donut - donut.spherein.space"),"Donut's site window is docked as the app");
        Assert(DockForm.IsDonutWindow(donut,Path.Combine(donut.Folder,"sphere-launcher.exe"),"Sphere") && !DockForm.IsDonutWindow(donut,Path.Combine(donut.Folder,"sphere-launcher.exe"),"Donut"),"The pre-rename launcher window is not recognised");
        Assert(!DockForm.IsDonutWindow(donut,Path.Combine(Path.GetTempPath(),"donut.exe"),"Donut") && !DockForm.IsDonutWindow(donut,"","Donut"),"A donut.exe outside the launcher folder is docked");
        using(var donutDock=new DockForm(new Preferences {PasswordsEnabled=false,MailEnabled=false,NotesEnabled=false,BlueDialEnabled=false,T3Enabled=false,WebTabsEnabled=false,DiscordProfiles=new List<DiscordProfile>{DockForm.InstalledDiscord("Discord","Discord.exe","Personal")}})) {
            var donutTabs=(List<TabButton>)Field(donutDock,"tabs");
            var donutProfiles=(List<DiscordProfile>)Field(donutDock,"profiles");
            Assert(donutTabs.Count==3 && donutTabs[2].Donut && donutTabs[2].Text=="Donut" && donutProfiles[2].Donut,"Donut tab missing or mislabeled");
            var isDiscord=donutDock.GetType().GetMethod("IsDiscordClient",BindingFlags.Instance|BindingFlags.NonPublic);
            Assert(!(bool)isDiscord.Invoke(donutDock,new object[]{2}),"Donut is treated as a Discord account");
            Assert((int)Field(donutDock,"selected")!=2,"Donut took the front tab when it joined");
            using(var stream=new MemoryStream()) {
                serializer.Serialize(stream,new Preferences {T3Enabled=false,WebTabsEnabled=false,PasswordsEnabled=false,MailEnabled=false,NotesEnabled=false,BlueDialEnabled=false,DiscordProfiles=donutProfiles.Where(p=>p!=null).ToList()}); stream.Position=0;
                using(var reopened=new DockForm((Preferences)serializer.Deserialize(stream)))
                    Assert(((List<DiscordProfile>)Field(reopened,"profiles")).Count(p=>p!=null && p.Donut)==1,"Donut tab was duplicated on restart");
            }
        }
        using(var rename=new RenameDialog("Personal",1.5f)) {
            Assert(rename.FormBorderStyle==FormBorderStyle.None,"Rename still uses a stock title bar");
            Assert(rename.AcceptButton is DialogButton && rename.CancelButton is DialogButton,"Rename uses stock Windows buttons");
            Materialize(rename);
            using(var preview=new Bitmap(rename.Width,rename.Height)) {
                rename.DrawToBitmap(preview,new Rectangle(Point.Empty,rename.Size));
                preview.Save(Path.Combine(Path.GetTempPath(),"MessengerDock-rename-preview.png"));
            }
        }
        foreach(var work in new[]{new Rectangle(0,0,3840,2088),new Rectangle(-2160,0,2160,3768),new Rectangle(3840,-200,1919,1039)}) {
            var pieces=Enumerable.Range(0,4).Select(i=>DockForm.CornerBounds(work,i)).ToArray();
            Assert(pieces.All(p=>work.Contains(p)),"Corner snap escaped monitor work area");
            Assert(pieces.Sum(p=>(long)p.Width*p.Height)==(long)work.Width*work.Height,"Corner snap leaves gaps or overlaps");
            Assert(pieces[0].Right==pieces[1].Left && pieces[0].Bottom==pieces[2].Top,"Corner edges do not meet");
        }
        Console.WriteLine("PASS: visible tab order, closed-tab skipping, shortcut cycling/wrapping and foreground scope; native navigation lookup restricted to the native process; focus transfer policy for active editors, native popups and other apps; explicit tab handoff preserved; per-client native header heights for Discord and Canary; closable/restorable tabs including all-closed state, styled rename dialog, no repeated native geometry changes; individual named account tabs, Personal label fits, plus menu, overflow across eleven clients, compact 32-DIP title bar; stable tab sizes at five widths; session isolation and saved preferences; no separate menu; native Snap styles; frame-free client; drag focus guard; corner bounds on three monitor layouts.");
    }
}
