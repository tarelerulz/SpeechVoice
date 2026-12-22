using System;
using System.IO;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Threading.Tasks;
using NAudio.Wave;

partial class Speech {
 CheckBox live=new CheckBox{Text="Live commands",Checked=true,AutoSize=true,Margin=new Padding(8,12,0,0)};
 WaveInEvent input;
 Queue<byte[]> queue=new Queue<byte[]>();
 List<byte> samples=new List<byte>();
 bool draining,voiced;
 int quiet;
 string before,after;
 const string guide="In another app, press Ctrl+Shift+F8 to start or finish dictation in the focused field. Ctrl+Shift+F9 reads highlighted text or stops playback.\n\nClick Record and pause briefly after each command. Say Stop dictation or click Finish.\n\nWithin text (or say “insert comma” or “full stop”)\nNew line • New paragraph • Comma • Period • Full stop • Question mark • Exclamation point • Colon • Semicolon • Open quote • Close quote\n\nSay separately\nDelete the last word • Scratch that (undo last dictated change) • Undo that • Copy text • Read that (ends recording)\n\nStart with Literal to dictate command words as text. Uncheck Live commands for ordinary Record / Finish mode. Edits apply at the end of this box.";
 ComboBox micPicker=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,Width=315};
 ProgressBar level=new ProgressBar{Width=128,Height=20,Margin=new Padding(7,7,5,0)};
 Button refreshMic,checkMic;
 string micFile=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SpeechVoice","input.txt");
 bool loadingMic;
 int received,maxPeak;
 bool recognized;
 string silentReason;
 string MicName(string s){return s.TrimEnd(' ', '(')+(s.Contains("(")&&!s.EndsWith(")")?")":"");}
 void FindMics(){
  loadingMic=true;
  try{
   string chosen=File.Exists(micFile)?File.ReadAllText(micFile):"";
   micPicker.Items.Clear();
   int saved=-1,headset=-1;
   for(int n=0;n<WaveInEvent.DeviceCount;n++){
    string s=WaveInEvent.GetCapabilities(n).ProductName;
    micPicker.Items.Add(MicName(s));
    if(s==chosen)saved=n;
    if(s.IndexOf("Logi USB Headset",StringComparison.OrdinalIgnoreCase)>=0)headset=n;
   }
   if(micPicker.Items.Count==0){status.Text="No microphone found. Connect one and click Refresh.";return;}
   micPicker.SelectedIndex=saved>=0?saved:headset>=0?headset:0;
   status.Text=chosen!=""&&saved<0?"Previous microphone is disconnected. Check the selected input.":"Click Record and speak. Watch the green microphone meter, then click Finish.";
  }catch(Exception ex){status.Text=ex.Message;}
  finally{loadingMic=false;}
 }
 void MicControls(FlowLayoutPanel panel){
  panel.SetFlowBreak(shortcuts,true);
  panel.Controls.Add(new Label{Text="Microphone",AutoSize=true,Margin=new Padding(4,6,5,0)});
  panel.Controls.Add(micPicker);panel.Controls.Add(level);
  refreshMic=new Button{Text="Refresh",AutoSize=true};refreshMic.Click+=delegate{FindMics();};panel.Controls.Add(refreshMic);
  checkMic=new Button{Text="Test Oido",AutoSize=true};checkMic.Click+=TestOido;panel.Controls.Add(checkMic);
  micPicker.SelectedIndexChanged+=delegate{
   if(loadingMic||micPicker.SelectedIndex<0)return;
   try{
    Directory.CreateDirectory(Path.GetDirectoryName(micFile));
    File.WriteAllText(micFile,WaveInEvent.GetCapabilities(micPicker.SelectedIndex).ProductName);
    status.Text="Saved microphone: "+micPicker.Text;
   }catch(Exception ex){status.Text=ex.Message;}
  };
  FindMics();
 }
 void EnableMic(bool yes){micPicker.Enabled=refreshMic.Enabled=checkMic.Enabled=yes;}
 async void TestOido(object sender,EventArgs args){
  if(busy||recording||draining||arming)return;
  Lock(true);status.Text="Testing Oido on a sample recording. Microphone off.";
  try{
   string test=await Task.Run(()=>CheckSpeech());
   bool ok=test.IndexOf("fellow Americans",StringComparison.OrdinalIgnoreCase)>=0||test.IndexOf("test of speech",StringComparison.OrdinalIgnoreCase)>=0;
   status.Text=ok?"Oido passed. Click Record to test your microphone.":"Sample transcription failed.";
   MessageBox.Show("Sample recording (microphone off)\n\n"+test,ok?"Oido passed":"Oido test failed");
  }catch(Exception ex){MessageBox.Show(ex.Message,"Oido test failed");status.Text="Could not run Oido.";}
  finally{Lock(false);}
 }

 void StartLive(){
  if(micPicker.SelectedIndex<0||micPicker.SelectedIndex>=WaveInEvent.DeviceCount||MicName(WaveInEvent.GetCapabilities(micPicker.SelectedIndex).ProductName)!=micPicker.Text)throw new Exception("Microphone changed. Click Refresh and choose your input.");
  received=maxPeak=0;recognized=false;silentReason=null;level.Value=0;
  player.Stop();samples.Clear();quiet=0;voiced=false;queue.Clear();
  input=new WaveInEvent{DeviceNumber=micPicker.SelectedIndex,WaveFormat=new WaveFormat(16000,16,1),BufferMilliseconds=50,NumberOfBuffers=6};
  var device=input;
  device.DataAvailable+=(s,e)=>{
   byte[] data=new byte[e.BytesRecorded];Buffer.BlockCopy(e.Buffer,0,data,0,data.Length);
   if(!IsDisposed&&IsHandleCreated)try{BeginInvoke((Action)(()=>{if(input==device)Frame(data);}));}catch(InvalidOperationException){}
  };
  device.RecordingStopped+=(s,e)=>{if(input==device){EndLive(true);status.Text=e.Exception==null?"Microphone stopped.":e.Exception.Message;}};
  try{device.StartRecording();}catch{input=null;device.Dispose();throw;}
  EnableMic(false);recording=true;live.Enabled=read.Enabled=false;record.Text="Finish";status.Text="Listening…   Pause between commands. Say “stop dictation” to finish.";
 }
 void Frame(byte[] data){
  long sum=0;int peak=0;received+=data.Length;
  for(int i=0;i+1<data.Length;i+=2){int v=BitConverter.ToInt16(data,i);sum+=v*v;peak=Math.Max(peak,Math.Abs(v));}
  maxPeak=Math.Max(peak,maxPeak);level.Value=Math.Min(100,(int)(Math.Sqrt(peak/32768.0)*140));
  bool speech=sum>85L*85*(data.Length/2);
  if(!draining&&received%16000<1600)status.Text=voiced||speech?"Voice detected. Pause to transcribe or click Finish.":recognized?"Listening for the next phrase…":"Listening on "+micPicker.Text+" • Speak and check the meter.";
  if(!live.Checked){samples.AddRange(data);voiced=maxPeak>=35;if(samples.Count>=640000){FlushPhrase();Drain();}return;}
  samples.AddRange(data);
  bool wasQuiet=!voiced;if(speech){recentVoice=Environment.TickCount;voiced=true;quiet=0;}else quiet++;
  if(!voiced&&samples.Count>320000)samples.RemoveRange(0,samples.Count-320000);
  if(speech&&wasQuiet&&samples.Count>32000)samples.RemoveRange(0,samples.Count-16000);
  if(voiced&&(quiet>=14||samples.Count>=640000)){FlushPhrase();Drain();}
 }
 void FlushPhrase(){
  if(voiced&&samples.Count>=6400)queue.Enqueue(samples.ToArray());
  samples.Clear();voiced=false;quiet=0;
 }
 void EndLive(bool discard){
  var d=input;input=null;
  if(d!=null){d.StopRecording();d.Dispose();}
  recording=false;level.Value=0;EnableMic(!draining);
  if(!discard&&!draining&&!voiced&&!recognized&&samples.Count>=9600&&maxPeak>=35)voiced=true;
  if(discard){queue.Clear();samples.Clear();voiced=false;}else FlushPhrase();
  if(!draining&&discard)Detach();
  record.Text="Record";record.Enabled=live.Enabled=read.Enabled=!draining;
 }
 string Decode(byte[] data){
  using(var w=new WaveFileWriter(Clip,new WaveFormat(16000,16,1)))w.Write(data,0,data.Length);
  try{return Raw(Clip);}finally{File.Delete(Clip);}
 }
 async void Drain(){
  if(draining)return;
  draining=true;bool play=false;string playback=null;
  try{
   while(queue.Count>0){
    var data=queue.Dequeue();status.Text="Transcribing…";
    string raw=(await Task.Run(()=>Decode(data))).Trim().ToLowerInvariant();
    if(!live.Checked&&raw.Length>0)raw="literal "+raw;
    if(!raw.StartsWith("literal ")){
     raw=Regex.Replace(raw,@"\bquestioned mark\b","question mark");
     raw=Regex.Replace(raw,@"\b(?:insert|add) (?="+pattern+")","");
    }
    if(raw.Length==0){status.Text=recording?"Listening…":"No speech detected.";continue;}
    bool literal=raw.StartsWith("literal ");
    bool stop=!literal&&Regex.IsMatch(raw,@"(^| )s?top dictation$");
    if(stop){raw=Regex.Replace(raw,@"(^| )s?top dictation$","").Trim();EndLive(true);}
    if(raw=="read that"||raw=="read aloud"){playback=target!=IntPtr.Zero?externalText:box.Text;EndLive(true);play=true;break;}
    if(raw=="copy text"||raw=="copy that"){string copy=target!=IntPtr.Zero?externalText:box.Text;if(copy.Length>0)Clipboard.SetText(copy);status.Text="Copied.";continue;}
    if(raw.Length>0){
     string formatted=Regex.IsMatch(raw,@"^(undo|undo that|scratch that|delete (the )?last word)$")?"":await Task.Run(()=>FormatPhrase(raw));
     ApplyPhrase(raw,formatted);recognized=true;
    }
    if(stop)status.Text="Dictation stopped.";
   }
  }catch(Exception ex){EndLive(true);MessageBox.Show(ex.Message,Text);status.Text="Dictation stopped.";}
  finally{
   draining=false;
   if(!recording){
    EnableMic(true);
    if(!recognized){
     silentReason=received==0?"No audio received. Click Refresh and select the Logi mic.":maxPeak<35?"Silent microphone. Check the headset mute switch or choose another input.":"No words recognized. Speak for a few seconds and check the meter.";
     status.Text=silentReason;
    }
    Detach();read.Enabled=record.Enabled=live.Enabled=true;record.Text="Record";}
  }
  if(play)ReadText(playback);
 }
 const string pattern=@"\b(new paragraph|new line|newline|comma|period|full stop|question mark|exclamation point|exclamation mark|colon|semicolon|open quote|close quote)\b";
 string FormatPhrase(string raw){
  if(raw.StartsWith("literal "))return Punct(raw.Substring(8));
  if(!Regex.IsMatch(raw,pattern))return Punct(raw);
  string result="";
  foreach(string part in Regex.Split(raw,pattern)){
   string p=part.Trim();if(p=="")continue;
   switch(p){
    case "new paragraph":result+="\r\n\r\n";break;
    case "new line":case "newline":result+="\r\n";break;
    case "comma":result+=",";break;
    case "period":case "full stop":result+=".";break;
    case "question mark":result+="?";break;
    case "exclamation point":case "exclamation mark":result+="!";break;
    case "colon":result+=":";break;
    case "semicolon":result+=";";break;
    case "open quote":result+=(result.Length>0&&!result.EndsWith("\n")?" ":"")+"“";break;
    case "close quote":result+="”";break;
    default:
     if(result.Length>0&&!result.EndsWith("\n")&&!result.EndsWith("“"))result+=" ";
     if(result.Length==0||Regex.IsMatch(result,@"[.!?\n“]\s*$"))p=char.ToUpperInvariant(p[0])+p.Substring(1);
     result+=Regex.Replace(p,@"\bi\b","I");break;
   }
  }
  return result;
 }
 void ApplyPhrase(string raw,string phrase){
  bool remote=target!=IntPtr.Zero;string old=remote?externalText:box.Text,next=old;
  if(raw=="undo that"||raw=="scratch that"||raw=="undo"){
   if(old!=after||before==null){status.Text="No unchanged dictation to undo.";return;}
   next=before;before=after=null;
  }else{
   if(raw=="delete last word"||raw=="delete the last word")next=Regex.Replace(old,@"[ \t]*\S+\s*$","");
   else if(phrase.Length>0){
    bool mark=",.?!:;".Contains(phrase.Substring(0,1));
    if(mark)next=next.TrimEnd(' ','\t','.',',','?','!',':',';');
    if(!mark&&next.Length>0&&!char.IsWhiteSpace(next[next.Length-1])&&!phrase.StartsWith("\r")&&!phrase.StartsWith("”")&&!next.EndsWith("“"))next+=" ";
    if(Regex.IsMatch(old,@"[,;:]$")&&phrase.Length>1&&phrase[1]!=' ')phrase=char.ToLowerInvariant(phrase[0])+phrase.Substring(1);
    next+=phrase;
   }
   if(next!=old){before=old;after=next;}
  }
  box.Text=remote?prefix+next:next;box.SelectionStart=box.TextLength;box.ScrollToCaret();
  if(remote){externalText=next;Deliver(old,next);}
  status.Text=recording?"Listening…   Last phrase: "+raw:"Dictation finished.";
 }
}











