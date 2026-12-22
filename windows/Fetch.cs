// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows.Forms;
using System.Threading.Tasks;
using Microsoft.Win32;
class Fetch{
 static string cache,root;
 static Label status;
 static void Show(string t){if(status==null)Console.WriteLine(t);else status.Invoke((Action)(()=>status.Text=t));}
 static string Hash(string p){using(var h=SHA256.Create())using(var f=File.OpenRead(p))return BitConverter.ToString(h.ComputeHash(f)).Replace("-","");}
 static void Run(string exe,string args){
  var info=new ProcessStartInfo(exe,args){UseShellExecute=false,CreateNoWindow=true,RedirectStandardError=true};
  using(var p=Process.Start(info)){string err=p.StandardError.ReadToEnd();p.WaitForExit();if(p.ExitCode!=0)throw new Exception(Path.GetFileName(exe)+" failed. "+err);}
 }
 static string Sys(string name){return Path.Combine(Environment.SystemDirectory,name);}
 static string D(string file){return Path.Combine(cache,file);}
 static void Zip(string file,Func<string,string> select){
  using(var z=ZipFile.OpenRead(D(file)))foreach(var e in z.Entries){
   if(e.Name.Length==0)continue;
   var n=select(e.FullName);if(n==null)continue;
   string p=Path.GetFullPath(n);
   if(!p.StartsWith(root+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))throw new Exception("Invalid archive path.");
   Directory.CreateDirectory(Path.GetDirectoryName(p));e.ExtractToFile(p,true);
  }
 }
 static void Tar(string file,params string[] names){
  string dir=file+".files";Directory.CreateDirectory(dir);
  Type t=Assembly.LoadFrom(Path.GetFullPath("unpack.dll")).GetType("ICSharpCode.SharpZipLib.BZip2.BZip2InputStream",true);
  using(var input=File.OpenRead(D(file)))using(var s=(Stream)Activator.CreateInstance(t,input))using(var output=File.Create(dir+".tar"))s.CopyTo(output);
  Run(Sys("tar.exe"),"-xf "+dir+".tar -C "+dir);
  foreach(string name in names){
   string[] list=Directory.GetFiles(dir,name,SearchOption.AllDirectories);
   if(list.Length!=1)throw new Exception("Unexpected archive entry: "+name);
   File.Copy(list[0],name.EndsWith(".lib")?name:"payload/engine/"+name,true);
  }
 }
 static bool NeedVC(){
  using(var k=Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64")){
   if(k==null||Convert.ToInt32(k.GetValue("Installed",0))!=1||Convert.ToInt32(k.GetValue("Minor",0))<40)return true;
  }
  foreach(string n in new[]{"msvcp140","msvcp140_atomic_wait","vcomp140","vcruntime140","vcruntime140_1"})if(!File.Exists(Sys(n+".dll")))return true;
  return false;
 }
 static void Work(bool build){
  root=Directory.GetCurrentDirectory();cache=Path.Combine(root,"cache");Directory.CreateDirectory(cache);
  Directory.CreateDirectory("payload/engine");Directory.CreateDirectory("payload/voice");Directory.CreateDirectory("payload/heart");
  foreach(string line in File.ReadAllLines("downloads.txt")){
   if(line.Trim()=="")continue;
   string[] a=line.Split(' ');string n=a[0];
   if(build&&!(n=="lib.zip"||n=="cc.zip"||n=="sharp.zip"||n=="c-api.h"||n=="sherpa.tar.bz2"||n.StartsWith("naudio.")))continue;
   if(!build&&(n=="cc.zip"||n=="c-api.h"))continue;
   if(n=="VC_redist.x64.exe"&&NeedVC()==false)continue;
   Show("Downloading and verifying "+n);
   if(!File.Exists(D(n))||Hash(D(n))!=a[1]){
    Run(Sys("curl.exe"),"-q -fsSL --retry 2 --connect-timeout 30 --max-time 1200 --proto =https -o cache/"+n+" "+a[2]);
    if(Hash(D(n))!=a[1])throw new Exception("Checksum mismatch for "+n+". Please contact the maintainer.");
   }
   if(n=="VC_redist.x64.exe"){
    Show("Complete the Microsoft Visual C++ setup window.");
    using(var p=Process.Start(new ProcessStartInfo(D(n),"/install /norestart"){UseShellExecute=true})){
     p.WaitForExit();if((p.ExitCode!=0&&p.ExitCode!=3010)||NeedVC())throw new Exception("Microsoft runtime setup did not complete. Restart Windows and retry.");
    }
   }
  }
  Show("Extracting verified files...");
  Zip("sharp.zip",n=>n=="lib/netstandard2.0/ICSharpCode.SharpZipLib.dll"?"unpack.dll":null);
  foreach(string f in new[]{"naudio.winmm.zip","naudio.core.zip"})Zip(f,n=>n.StartsWith("lib/netstandard2.0/")&&n.EndsWith(".dll")?"payload/"+Path.GetFileName(n):null);
  if(build){
   Zip("lib.zip",n=>n=="include/audiocpp.h"||n=="libs/audiocpp.lib"?Path.GetFileName(n):null);
   Tar("sherpa.tar.bz2","sherpa-onnx-c-api.lib");
   File.Copy(D("c-api.h"),"c-api.h",true);
   if(!File.Exists("cc/bin/clang.exe"))Zip("cc.zip",n=>{
    string x=n.Substring(n.IndexOf('/')+1);
    return x.StartsWith("bin/")||x.StartsWith("include/")||x.StartsWith("lib/")||x.StartsWith("x86_64-w64-mingw32/")?"cc/"+x:null;
   });
   return;
  }
  Tar("sherpa.tar.bz2","sherpa-onnx-c-api.dll","onnxruntime.dll","onnxruntime_providers_shared.dll");
  Tar("punct.tar.bz2","model.int8.onnx","bpe.vocab");
  Zip("lib.zip",n=>n=="libs/audiocpp.dll"?"payload/engine/audiocpp.dll":null);
  Zip("audio.zip",n=>n=="audiocpp_cli.exe"||n=="LICENSE"||n.StartsWith("model_specs/")||(n.StartsWith("ggml")&&n.EndsWith(".dll"))?"payload/engine/"+n:null);
  Zip("es.zip",n=>n.StartsWith("espeakng_loader/")?"payload/engine/"+n:null);
  Zip("ff.zip",n=>n.StartsWith("imageio_ffmpeg/binaries/")&&n.EndsWith(".exe")?"payload/engine/ffmpeg.exe":null);
  foreach(string n in new[]{"nemo8.tnm","nemo_lm.tlm","heart/heart-f32.gguf","heart/config.json","voice/heart-nano-f32.gguf"})File.Copy(D(Path.GetFileName(n)),"payload/"+n,true);
  foreach(string n in new[]{"NAudio.Core.dll","NAudio.WinMM.dll","engine/ggml.dll","engine/ggml-cpu-x64.dll","engine/espeakng_loader/espeak-ng.dll","engine/ffmpeg.exe","engine/audiocpp_cli.exe"})if(!File.Exists("payload/"+n))throw new Exception("Missing "+n);
 }
 [STAThread] static int Main(string[] args){
  if(args.Length>0){Work(args[0]=="build");return 0;}
  Application.EnableVisualStyles();
  var f=new Form{Text="SpeechVoice setup",Width=510,Height=140,ControlBox=false,StartPosition=FormStartPosition.CenterScreen};
  status=new Label{Dock=DockStyle.Fill,TextAlign=System.Drawing.ContentAlignment.MiddleCenter};
  f.Controls.Add(status);f.Controls.Add(new ProgressBar{Dock=DockStyle.Bottom,Style=ProgressBarStyle.Marquee});
  int code=1;
  f.Shown+=async delegate{try{await Task.Run(()=>Work(false));code=0;}catch(Exception ex){File.WriteAllText("failure.txt",status.Text+" "+ex.Message);}finally{f.Close();}};
  Application.Run(f);return code;
 }
}
