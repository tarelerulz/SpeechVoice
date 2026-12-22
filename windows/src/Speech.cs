using System;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Drawing;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Media;

partial class Speech : Form {
 [DllImport("winmm.dll",CharSet=CharSet.Unicode)] static extern int mciSendString(string cmd,StringBuilder result,int length,IntPtr window);
 [DllImport("winmm.dll",CharSet=CharSet.Unicode)] static extern bool mciGetErrorString(int code,StringBuilder text,int length);
 static void Mic(string cmd){
  int code=mciSendString(cmd,null,0,IntPtr.Zero);
  if(code!=0){var s=new StringBuilder(512);mciGetErrorString(code,s,512);throw new Exception(s+" Check your default recording device and Windows microphone privacy settings.");}
 }
 string temp=Path.Combine(Path.GetTempPath(),"Speech-"+Guid.NewGuid().ToString("N"));
 string Clip {get{return Path.Combine(temp,"mic.wav");}}
 string Voice {get{return Path.Combine(temp,"voice.wav");}}
 TextBox box=new TextBox();
 Label status=new Label();
 FlowLayoutPanel bar=new FlowLayoutPanel();
 readonly string[] rates={"0.75","1.0","1.25","1.5","1.75","2.0"};
 ComboBox speed=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,Width=100};
 ComboBox speaker=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,Width=155};
 string rate="1.5";
 bool nano=true;
 void PlaybackControls(){
  var panel=new FlowLayoutPanel{Dock=DockStyle.Top,AutoSize=true,Padding=new Padding(0,4,0,7)};
  foreach(string r in rates)speed.Items.Add(r+"×");
  speed.SelectedIndex=3;
  speaker.Items.AddRange(new object[]{"Heart Nano","Heart"});speaker.SelectedIndex=0;
  panel.Controls.Add(new Label{Text="Playback speed",AutoSize=true,Margin=new Padding(4,6,6,0)});
  panel.Controls.Add(speed);
  panel.Controls.Add(new Label{Text="Voice",AutoSize=true,Margin=new Padding(18,6,6,0)});
  panel.Controls.Add(speaker);
  panel.SetFlowBreak(speaker,true);panel.Controls.Add(shortcuts);MicControls(panel);Controls.Add(panel);DesktopSetup();
 }
 Button record,read;
 SoundPlayer player=new SoundPlayer();
 bool recording,busy; volatile bool stopped;
 Button Add(string name,EventHandler action){
  var b=new Button{Text=name,AutoSize=true,Height=40,FlatStyle=FlatStyle.Flat,BackColor=Color.FromArgb(28,84,99),ForeColor=Color.White,Padding=new Padding(6,3,6,3)};
  b.Click+=action;bar.Controls.Add(b);return b;
 }
 Speech(){
  Directory.CreateDirectory(temp);SetupEngines();
  Text="SpeechVoice 1.2   |   Oido + Heart"; Font=new Font("Segoe UI",11);BackColor=Color.FromArgb(241,246,247);
  ClientSize=new Size(990,550);MinimumSize=new Size(690,420);Padding=new Padding(16);
  bar.Dock=DockStyle.Top;bar.AutoSize=true;
  box.Multiline=true;box.Dock=DockStyle.Fill;box.ScrollBars=ScrollBars.Vertical;box.Font=new Font("Segoe UI",14);box.AcceptsReturn=true;
  status.Dock=DockStyle.Bottom;status.Height=42;status.TextAlign=ContentAlignment.MiddleLeft;
  status.Text="Click Dictate to email, then click your message within five seconds. Record writes here.";
  Controls.Add(box);PlaybackControls();Controls.Add(bar);Controls.Add(status);
  record=Add("Record",Record);
  Add("Dictate to email",TargetButton);
  read=Add("Read aloud",Read);
  Add("Stop audio",delegate{stopped=true;player.Stop();if(!busy&&!recording)status.Text="Stopped.";});
  Add("Copy",delegate{try{if(box.TextLength>0)Clipboard.SetText(box.Text);}catch(Exception ex){status.Text=ex.Message;}});
  Add("Read clipboard",delegate(object sender,EventArgs e){if(recording||busy||draining)return;try{ReadText(Clipboard.GetText());}catch(Exception ex){status.Text=ex.Message;}});
  var pin=new CheckBox{Text="On top",AutoSize=true,Margin=new Padding(8,12,0,0)};
  pin.CheckedChanged+=delegate{TopMost=pin.Checked;};bar.Controls.Add(pin);
  bar.Controls.Add(live);Add("Commands",delegate{MessageBox.Show(guide,"Voice commands");});
  FormClosing+=delegate(object s,FormClosingEventArgs e){if(busy||draining){e.Cancel=true;return;}if(input!=null)EndLive(true);player.Dispose();if(recording)mciSendString("close capture",null,0,IntPtr.Zero);try{Directory.Delete(temp,true);}catch(IOException){}};
 }
 void Lock(bool value){busy=value;EnableMic(!value);speed.Enabled=speaker.Enabled=!value;read.Enabled=record.Enabled=!busy;box.ReadOnly=busy;}
 static string Run(string exe,string args){
  var start=new ProcessStartInfo(exe,args){UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
  using(var p=Process.Start(start)){
   var err=p.StandardError.ReadToEndAsync();string result=p.StandardOutput.ReadToEnd();p.WaitForExit();
   if(p.ExitCode!=0)throw new Exception(err.Result.Trim().Length==0?"Speech engine failed.":System.Text.RegularExpressions.Regex.Replace(err.Result,@"(?m)^load_backend:.*$","").Trim());
   return result;
  }
 }
 string Recognize(string file){return Punct(Raw(file));}
 void Record(object sender,EventArgs e){
  if(busy||arming)return;
  try{
   if(input==null){if(!draining)StartLive();}
   else{EndLive(false);status.Text="Finishing…";Drain();}
  }catch(Exception ex){status.Text="Microphone error: "+ex.Message;MessageBox.Show(status.Text,Text);}
 }
 void Speak(string t){
  Run(@"engine\audiocpp_cli.exe","--task tts --family sanotts --model "+(nano?"voice":"heart")+" --backend cpu --session-option sanotts.espeak_library_path=engine/espeakng_loader/espeak-ng.dll --session-option sanotts.espeak_data_path=engine/espeakng_loader/espeak-ng-data --text \""+t.Replace('"','\'').Replace('\r',' ').Replace('\n',' ').Replace('\\','/')+"\" --out \""+Voice+"\"");
 }
 Task<byte[]> Prepare(string text){
  return Task.Run(()=>{
   string mid=Path.Combine(temp,"mid.raw"),output=Path.Combine(temp,"out.raw");
   byte[] w=VoiceHeader(text,mid);
   Run(@"engine\ffmpeg.exe","-nostdin -loglevel error -y -f s16le -ar 24000 -ac 1 -i \""+mid+"\" -af "+(nano?"highshelf=f=3000:g=3,":"")+"acompressor=threshold=-26dB:ratio=2.5:attack=2:release=30:knee=6:makeup=11dB"+(rate=="1.0"?"":",atempo="+rate)+" -f s16le \""+output+"\"");
   byte[] pcm=File.ReadAllBytes(output);
   if(pcm.Length==0||pcm.Length%2!=0)throw new Exception("No playable speech returned.");
   Array.Resize(ref w,44+pcm.Length);
   BitConverter.GetBytes(w.Length-8).CopyTo(w,4);
   BitConverter.GetBytes(pcm.Length).CopyTo(w,40);
   Buffer.BlockCopy(pcm,0,w,44,pcm.Length);
   int start=44,end=w.Length;
   while(start<end && Math.Abs((int)BitConverter.ToInt16(w,start))<55)start+=2;
   while(end>start && Math.Abs((int)BitConverter.ToInt16(w,end-2))<55)end-=2;
   if(start==end)return w;
   start=Math.Max(44,start-1920);end=Math.Min(w.Length,end+4320);
   byte[] result=new byte[44+end-start];
   Buffer.BlockCopy(w,0,result,0,44);
   Buffer.BlockCopy(w,start,result,44,end-start);
   BitConverter.GetBytes(result.Length-8).CopyTo(result,4);
   BitConverter.GetBytes(result.Length-44).CopyTo(result,40);
   return result;
  });
 }
 void Read(object sender,EventArgs e){ReadText(box.SelectionLength>0?box.SelectedText:box.Text);}
 async void ReadText(string t){
  if(string.IsNullOrWhiteSpace(t)){status.Text="Enter some text first.";return;}
  if(t.Length>8000){status.Text="Select up to 8,000 characters at a time.";return;}
  rate=rates[speed.SelectedIndex];nano=speaker.SelectedIndex==0;Lock(true);player.Stop();stopped=false;
  try{
   t=System.Text.RegularExpressions.Regex.Replace(t,@"\s+"," ").Trim();
   int part=0;var lines=new System.Collections.Generic.List<string>();
   while(t.Length>0&&!stopped){
    int n=Math.Min(220,t.Length);
    if(n<t.Length){
     int cut=t.LastIndexOfAny(new char[]{'.','!','?',':',';'},n-1);
     if(cut<40)cut=t.LastIndexOf(' ',n-1);
     if(cut>0)n=cut+1;
    }
    string line=t.Substring(0,n).Trim();t=t.Substring(n).TrimStart();
    if(!System.Text.RegularExpressions.Regex.IsMatch(line,@"[\p{L}\p{N}]"))continue;
    line=line.TrimStart('-',' ');
    lines.Add(line);
   }
   status.Text="Preparing "+speaker.Text+" at "+speed.Text+"...";
   Task<byte[]> pending=lines.Count>0?Prepare(lines[0]):null;
   while(pending!=null){
    byte[] audio=await pending;
    if(stopped)break;
    player.Dispose();
    using(var stream=new MemoryStream(audio,false)){
     player=new SoundPlayer(stream);player.Load();
     status.Text=speed.Text+"   |   Reading section "+(++part)+" of "+lines.Count+"   |   Stop audio to end playback.";
     pending=part<lines.Count?Prepare(lines[part]):null;
     try{await Task.Run(()=>{if(!stopped)player.PlaySync();});}
     catch{if(pending!=null)pending.Wait();throw;}
    }
   }
   status.Text=stopped?"Stopped.":part==0?"Enter words or numbers to read.":"Finished reading.";
  }  catch(Exception ex){MessageBox.Show(ex.Message,Text);status.Text="Speech failed.";}finally{Lock(false);}
 }
 [STAThread] static int Main(){
  Directory.SetCurrentDirectory(AppDomain.CurrentDomain.BaseDirectory);Application.EnableVisualStyles();
  var app=new Speech();
  Application.Run(app);return 0;
 }
}









