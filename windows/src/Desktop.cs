using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Windows.Automation;
using System.Threading.Tasks;
partial class Speech {
 [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h,int id,uint mods,uint key);
 [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h,int id);
 [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] static extern uint SendInput(uint count,KeyInput[] keys,int size);
 [StructLayout(LayoutKind.Explicit,Size=40)] struct KeyInput{
  [FieldOffset(0)]public uint type;
  [FieldOffset(10)]public ushort scan;
  [FieldOffset(12)]public uint flags;
 }
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder s,int n);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h,uint m,IntPtr a,string b,uint flags,uint timeout,out IntPtr result);
 [DllImport("user32.dll",EntryPoint="SendMessageTimeoutW")] static extern IntPtr SendInt(IntPtr h,uint m,IntPtr a,IntPtr b,uint flags,uint timeout,out IntPtr result);
 IntPtr target,edit;
 AutomationElement field;
 string externalText="",prefix="";
 bool fetching;
 Timer guard=new Timer{Interval=250};
 Label shortcuts=new Label{AutoSize=true,Padding=new System.Windows.Forms.Padding(4,4,4,7)};
 class Notice : Form {
  protected override bool ShowWithoutActivation {get{return true;}}
  protected override CreateParams CreateParams {get{var p=base.CreateParams;p.ExStyle|=0x08000000|0x80|0x20;return p;}}
  public Label msg=new Label{Dock=DockStyle.Fill,TextAlign=System.Drawing.ContentAlignment.MiddleCenter,ForeColor=System.Drawing.Color.White};
  public Notice(){
   ShowInTaskbar=false;TopMost=true;FormBorderStyle=FormBorderStyle.None;StartPosition=FormStartPosition.Manual;
   Font=new System.Drawing.Font("Segoe UI",11,System.Drawing.FontStyle.Bold);
   ClientSize=new System.Drawing.Size(430,70);Controls.Add(msg);
  }
 }
 Notice notice=new Notice();
 Timer hideNotice=new Timer{Interval=5000};
 bool arming;
 int recentVoice,started;
 void Banner(string s,bool hold=false){
  if(IsDisposed||notice.IsDisposed)return;
  hideNotice.Stop();
  var r=Screen.FromPoint(Cursor.Position).WorkingArea;
  notice.Location=new System.Drawing.Point(r.Right-notice.Width-16,r.Top+18);
  notice.BackColor=System.Drawing.Color.FromArgb(21,77,87);
  notice.msg.Text=s;
  if(!notice.Visible)notice.Show();
  if(!hold)hideNotice.Start();
 }
 async void TargetButton(object sender,EventArgs e){
  if(recording){Record(null,EventArgs.Empty);return;}
  if(arming||busy||draining||fetching)return;
  arming=true;
  try{
   for(int n=5;n>0;n--){
    Banner("Click inside your email or document now.\nDictation starts in "+n+" seconds.",true);
    await Task.Delay(1000);
    if(IsDisposed||recording||busy||draining||!arming)return;
   }
   if(GetForegroundWindow()==Handle){Banner("Click inside another app before the countdown ends.");return;}
   Shortcut(81);
  }finally{arming=false;}
 }
 void Signal(){
  if(!recording||target==IntPtr.Zero)return;
  string line=draining?"Transcribing…":Environment.TickCount-recentVoice<850?"Voice detected":Environment.TickCount-started>3500?"Listening • No voice detected right now":"Listening…";
  notice.msg.Text=line+"\nCtrl+Shift+F8 to finish";
 }

 void DesktopSetup(){
  hideNotice.Tick+=delegate{hideNotice.Stop();notice.Hide();};
  guard.Tick+=delegate{Signal();};
  FormClosed+=delegate{hideNotice.Dispose();notice.Dispose();};
  Shown+=delegate{
   bool d=RegisterHotKey(Handle,81,0x4006,119),r=RegisterHotKey(Handle,82,0x4006,120);
   shortcuts.Text="Other apps     Ctrl+Shift+F8   "+(d?"Dictate / stop":"Unavailable")+"       Ctrl+Shift+F9   "+(r?"Read selection / stop":"Unavailable");
  };
  guard.Tick+=delegate{
   if(target!=IntPtr.Zero&&recording&&!SameTarget()){
    EndLive(false);status.Text="Focus changed. Dictation stopped.";Banner(status.Text);Drain();
   }
  };
  FormClosed+=delegate{guard.Dispose();UnregisterHotKey(Handle,81);UnregisterHotKey(Handle,82);};
 }
 protected override void WndProc(ref Message m){
  if(m.Msg==0x312){Shortcut(m.WParam.ToInt32());return;}
  base.WndProc(ref m);
 }
 bool SameTarget(){
  try{return GetForegroundWindow()==target&&field!=null&&field.Current.HasKeyboardFocus&&!field.Current.IsPassword&&Automation.Compare(field,AutomationElement.FocusedElement);}
  catch{return false;}
 }
 void Detach(){
  if(target!=IntPtr.Zero&&notice.Visible)Banner(externalText.Length>0?"Dictation stopped. Transcript in SpeechVoice.":(silentReason??"Stopped. No text recognized."));guard.Stop();target=edit=IntPtr.Zero;field=null;Text="SpeechVoice 1.2   |   Oido + Heart";
 }
 void Attach(IntPtr window,AutomationElement f){
  if(f==null||f.Current.IsPassword||!f.Current.IsEnabled||!f.Current.HasKeyboardFocus)throw new Exception("Choose an editable text field first.");
  object val;
  if(f.TryGetCurrentPattern(ValuePattern.Pattern,out val)){
   if(((ValuePattern)val).Current.IsReadOnly)throw new Exception("The selected field is read only.");
  }else if(f.Current.ControlType!=ControlType.Edit&&f.Current.ControlType!=ControlType.Document)throw new Exception("Choose a text editor or document first.");
  field=f;target=window;
  if(!SameTarget())throw new Exception("The active field changed.");
  var h=new IntPtr(f.Current.NativeWindowHandle);var name=new StringBuilder(80);
  GetClassName(h,name,80);
  edit=name.ToString().Equals("Edit",StringComparison.OrdinalIgnoreCase)||name.ToString().StartsWith("WindowsForms10.EDIT",StringComparison.OrdinalIgnoreCase)?h:IntPtr.Zero;
  externalText="";prefix=box.Text+(box.TextLength==0?"":Environment.NewLine);before=after=null;
 }
 static string EditContent(AutomationElement f){
  object p;
  if(f.TryGetCurrentPattern(TextPattern.Pattern,out p))return ((TextPattern)p).DocumentRange.GetText(65536);
  if(f.TryGetCurrentPattern(ValuePattern.Pattern,out p))return ((ValuePattern)p).Current.Value;
  return "";
 }
 static string Selection(AutomationElement f){
  if(f==null||f.Current.IsPassword)return "";
  IntPtr h=new IntPtr(f.Current.NativeWindowHandle),sel;
  var name=new StringBuilder(80);GetClassName(h,name,80);

  if((name.ToString().Equals("Edit",StringComparison.OrdinalIgnoreCase)||name.ToString().StartsWith("WindowsForms10.EDIT",StringComparison.OrdinalIgnoreCase))&&
     SendInt(h,0xb0,IntPtr.Zero,IntPtr.Zero,2,400,out sel)!=IntPtr.Zero){
   int a=(int)(sel.ToInt64()&65535),b=(int)((sel.ToInt64()>>16)&65535);
   if(b>a&&b<65535){var text=EditContent(f);if(text!=null&&text.Length>=b)return text.Substring(a,b-a);}
  }
  for(int i=0;i<6&&f!=null;i++,f=TreeWalker.ControlViewWalker.GetParent(f)){
   object p;
   if(f.TryGetCurrentPattern(TextPattern.Pattern,out p)){
    var ranges=((TextPattern)p).GetSelection();
    var s=new StringBuilder();
    foreach(var range in ranges){string t=range.GetText(8001);if(t.Length>0){if(s.Length>0)s.AppendLine();s.Append(t);}if(s.Length>8000)break;}
    if(s.Length>0)return s.ToString();
   }
   if(f.Current.ControlType==ControlType.Window)break;
  }
  return "";
 }
 async void Shortcut(int id){
  arming=false;if(fetching)return;
  if(id==82&&busy){stopped=true;player.Stop();return;}
  if(id==81&&recording){Banner("Finishing dictation…");Record(null,EventArgs.Empty);return;}
  if(busy||recording||draining)return;
  IntPtr window=GetForegroundWindow();
  if(window==Handle){if(id==82)Read(null,EventArgs.Empty);else TargetButton(null,EventArgs.Empty);return;}
  fetching=true;
  try{
   if(id==82){
    string t=await Task.Run(()=>Selection(AutomationElement.FocusedElement));
    if(IsDisposed||window!=GetForegroundWindow()||recording||busy||draining)return;
    if(string.IsNullOrWhiteSpace(t))throw new Exception("No accessible selection. Try copying the text and choosing Read clipboard.");
    ReadText(t);
   }else{
    Attach(window,AutomationElement.FocusedElement);live.Checked=true;StartLive();started=Environment.TickCount;recentVoice=unchecked(started-2000);Banner("Listening…  Speak now.\nCtrl+Shift+F8 to finish",true);guard.Start();
    Text="Listening   |   Ctrl+Shift+F8 to stop";status.Text="Dictating to the active field. Ctrl+Shift+F8 stops.";
   }
  }catch(Exception e){Detach();status.Text=e.Message;Banner(e.Message);System.Media.SystemSounds.Beep.Play();}
  finally{fetching=false;}
 }
 void Deliver(string old,string next){
  if(old==next)return;
  if(!SameTarget()){Banner("Focus changed. Text kept in SpeechVoice.");return;}
  int k=0;while(k<old.Length&&k<next.Length&&old[k]==next[k])k++;
  string add=next.Substring(k);
  IntPtr result;
  if(edit!=IntPtr.Zero){
   if(k<old.Length){
    if(SendInt(edit,0xb0,IntPtr.Zero,IntPtr.Zero,2,400,out result)==IntPtr.Zero)throw new Exception("Cannot verify the edit.");
    int pos=(int)(result.ToInt64()&65535);
    string content=EditContent(field);
    if(pos==65535||pos!=((result.ToInt64()>>16)&65535)||pos>content.Length||!content.Substring(0,pos).EndsWith(old,StringComparison.Ordinal)||!SameTarget())throw new Exception("Cursor moved. Edit kept in SpeechVoice.");
    if(SendInt(edit,0xb1,new IntPtr(pos-old.Length+k),new IntPtr(pos),2,400,out result)==IntPtr.Zero)throw new Exception("Selection failed.");
   }
   if(!SameTarget()||SendMessageTimeout(edit,0xc2,new IntPtr(1),add,2,600,out result)==IntPtr.Zero)throw new Exception("Editor refused text.");
   return;
  }
  if(k<old.Length)throw new Exception("This field supports insertion only. Edit kept in SpeechVoice.");
  if(ModifierKeys!=Keys.None)throw new Exception("Release modifier keys before dictating.");
  var keys=new KeyInput[add.Length*2];
  for(int i=0;i<add.Length;i++){
   keys[i*2]=new KeyInput{type=1,scan=add[i],flags=4};
   keys[i*2+1]=new KeyInput{type=1,scan=add[i],flags=6};
  }
  if(!SameTarget()||SendInput((uint)keys.Length,keys,40)!=keys.Length)throw new Exception("Windows blocked typing. Text kept in SpeechVoice.");
 }
}




