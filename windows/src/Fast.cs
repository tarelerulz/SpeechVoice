using System;
using System.Text;
using System.IO;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

partial class Speech{
 [DllImport("kernel32.dll")] static extern bool IsProcessorFeaturePresent(uint feature);
 sealed class Worker:IDisposable{
  Process proc;
  bool disposed;
  StreamWriter input;
  readonly string exe,args;
  readonly object sync=new object();
  public Worker(string name,string command){exe=name;args=command;}
  public string Ask(string line){
   lock(sync){
    if(disposed)throw new ObjectDisposedException("worker");
    try{
     if(proc==null||proc.HasExited){
      Close();
      var psi=new ProcessStartInfo(Path.GetFullPath(exe),args){
       WorkingDirectory=Directory.GetCurrentDirectory(),CreateNoWindow=true,UseShellExecute=false,
       RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
       StandardOutputEncoding=new UTF8Encoding(false)};
      psi.EnvironmentVariables["TASR_THREADS"]="3";
      proc=Process.Start(psi);proc.BeginErrorReadLine();
      input=new StreamWriter(proc.StandardInput.BaseStream,new UTF8Encoding(false)){AutoFlush=true};
     }
     input.WriteLine(line.Replace('\n',' ').Replace('\r',' '));
     var t=proc.StandardOutput.ReadLineAsync();
     if(!t.Wait(30000))throw new TimeoutException("Speech worker timed out.");
     if(t.Result==null)throw new IOException("Speech worker exited.");
     return t.Result;
    }catch{Close();throw;}
   }
  }
  void Close(){
   if(proc==null)return;
   try{if(input!=null)input.Dispose();}catch{}
   try{if(!proc.WaitForExit(500))proc.Kill();}catch{}
   proc.Dispose();proc=null;input=null;
  }
  public void Dispose(){lock(sync){disposed=true;Close();}}
 }
 Worker speechEngine,voiceEngine;
 Worker punctuation=new Worker(@"engine\punct.exe","--serve");
 bool fast;
 void SetupEngines(){
  fast=IsProcessorFeaturePresent(39)&&File.Exists("oido-fast2.exe");
  speechEngine=new Worker(fast?"oido-fast2.exe":"oido.exe","nemo8.tnm --lm nemo_lm.tlm --beam 4 --serve");
  voiceEngine=new Worker(@"engine\voice.exe","\""+Path.Combine(temp,"mid.raw")+"\"");
  Shown+=delegate{
   if(Environment.GetEnvironmentVariable("SPEECHVOICE_PRELOAD")=="0")return;
   var engine=speechEngine;
   Task.Run(()=>{try{engine.Ask("");}catch{}});
   Task.Run(()=>{try{punctuation.Ask("ready");}catch{}});
   Task.Run(()=>{try{voiceEngine.Ask("WARM");}catch{}});
  };
  FormClosed+=delegate{speechEngine.Dispose();punctuation.Dispose();voiceEngine.Dispose();};
 }
 string Raw(string file){
  string line;
  try{line=speechEngine.Ask(file);}
  catch{
   if(!fast)throw;
   fast=false;speechEngine.Dispose();
   speechEngine=new Worker("oido.exe","nemo8.tnm --lm nemo_lm.tlm --beam 4 --serve");
   line=speechEngine.Ask(file);
  }
  if(!line.StartsWith(file+"\t",StringComparison.Ordinal))throw new IOException("Unexpected Oido response.");
  return line.Substring(file.Length+1).Trim();
 }
 string Punct(string raw){
  if(raw.Length==0)return "";
  try{
   string p=punctuation.Ask(raw).Trim().TrimEnd(',',' ');
   if(p.Length>0)return p+(".!?".Contains(p.Substring(p.Length-1))?"":".");
  }catch{}
  return raw;
 }
 byte[] VoiceHeader(string text,string mid){
  try{
   var line=voiceEngine.Ask((nano?"N":"H")+text);
   if(!line.StartsWith("OK ")||new FileInfo(mid).Length!=long.Parse(line.Substring(3))*2)throw new IOException("Voice failed");
   using(var ms=new MemoryStream())using(var w=new BinaryWriter(ms)){
    w.Write(Encoding.ASCII.GetBytes("RIFF"));w.Write(36);w.Write(Encoding.ASCII.GetBytes("WAVEfmt "));
    w.Write(16);w.Write((short)1);w.Write((short)1);w.Write(24000);w.Write(48000);w.Write((short)2);w.Write((short)16);
    w.Write(Encoding.ASCII.GetBytes("data"));w.Write(0);return ms.ToArray();
   }
  }catch{
   Speak(text);
   byte[] wav=File.ReadAllBytes(Voice);
   if(wav.Length<48||BitConverter.ToInt32(wav,24)!=24000||BitConverter.ToInt16(wav,22)!=1||BitConverter.ToInt16(wav,34)!=16||Encoding.ASCII.GetString(wav,36,4)!="data")throw new IOException("Unsupported voice format");
   string file=Path.Combine(temp,"in.raw");
   using(var f=File.Create(file))f.Write(wav,44,wav.Length-44);
   Run(@"engine\finish.exe","3 -40 "+(nano?"6":"4")+" \""+file+"\" \""+mid+"\"");
   return wav;
  }
 }
 string CheckSpeech(){
  if(File.Exists(@"engine\dictation-check.wav"))return Recognize(@"engine\dictation-check.wav");
  bool saved=nano;nano=true;
  try{
   Speak("This is a test of speech on Windows.");
   Run(@"engine\ffmpeg.exe","-nostdin -loglevel error -y -i \""+Voice+"\" -ac 1 -ar 16000 \""+Clip+"\"");
   return Recognize(Clip);
  }finally{nano=saved;File.Delete(Clip);}
 }
}


