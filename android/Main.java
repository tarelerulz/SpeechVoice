package net.tarelerulz.speechvoice;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

public class Main extends Activity {
    static final ExecutorService worker=Executors.newSingleThreadExecutor();
    static native void warm(String dir,String library);
    static native String transcribe(String dir,short[] samples);
    static native short[] synthesize(String dir,String library,String text,int mode,boolean clarity,boolean first);
    static native int features();
    static final String[] presets={"cpu-neon","cpu-dotprod","cpu-dotprod16","cpu-fp16","cpu-fp16-pw","cpu-dotprod-fp16"};
    static final int[] requirements={0,1,1,2,2,3};
    static final int[] menuOrder={0,4,3,2,1,5};
    int engine=0,featuresMask=0;
    String oido="Oido";
    Button selector,compare;
    Switch clarityToggle;
    boolean clarity=true;
    volatile boolean checking;
    int[] supported(){
        int[] list=new int[6];int n=0;
        for(int id:menuOrder)if((featuresMask&requirements[id])==requirements[id])list[n++]=id;
        return Arrays.copyOf(list,n);
    }
    void refreshSelector(){
        selector.setText(presets[engine]+"  ▾");
        selector.setContentDescription("Heart Nano engine: "+presets[engine]);
    }
    void chooseEngine(){
        hide();
        int[] ids=supported();String[] labels=new String[ids.length];int selected=0;
        for(int i=0;i<ids.length;i++){labels[i]=presets[ids[i]];if(ids[i]==engine)selected=i;}
        new AlertDialog.Builder(this).setTitle("Heart Nano engine")
            .setSingleChoiceItems(labels,selected,(dlg,i)->{
                engine=ids[i];getPreferences(0).edit().putInt("heartMode",engine).apply();refreshSelector();
                state.setText(engine==0?"NEON  ·  Original precision":"Experimental  ·  Listen for changes in clarity");
                dlg.dismiss();
            }).setNegativeButton("Cancel",null).show();
    }
    void benchmark(){
        if(busy||!ready)return;
        hide();busy=checking=true;controls();state.setText("Warming up Heart Nano…");
        final int[] ids=supported();
        worker.execute(()->{
            try{
                String phrase="I don't know if you can hear me, but this is a test of the voice on my phone.";
                long[][] times=new long[6][3];
                String lib=getApplicationInfo().nativeLibraryDir+"/libespeak-ng.so";
                for(int pass=0;pass<4;pass++)for(int i=0;i<ids.length;i++){
                    if(disposed||!checking){ui(()->done("Comparison stopped"));return;}
                    final int id=ids[(i+pass)%ids.length], round=pass;
                    ui(()->state.setText((round==0?"Warm-up":"Run "+round+" of 3")+"  ·  "+presets[id]));
                    long start=System.nanoTime();
                    short[] sound=synthesize(root,lib,phrase,id,clarity,true);
                    long elapsed=System.nanoTime()-start;
                    if(sound.length==0)throw new IOException("No speech generated");
                    if(pass>0)times[id][pass-1]=elapsed;
                }
                StringBuilder results=new StringBuilder((clarity?"Clarity on":"Clarity off")+"\nSame sentence, three timed runs per engine. Lower is faster. Playback excluded.\n");
                for(int id:ids)Arrays.sort(times[id]);
                for(int id:ids)results.append(String.format(Locale.US,"\n%s\n%.1f ms   ·   %.2f× NEON\n",presets[id],times[id][1]/1e6,(double)times[0][1]/times[id][1]));
                ui(()->{
                    if(!checking){done("Comparison stopped");return;}
                    done(oido+"  ·  Comparison complete");
                    new AlertDialog.Builder(this).setTitle("Heart Nano  ·  Median time").setMessage(results.toString())
                        .setPositiveButton("Done",null).setNeutralButton("Copy",(dlg,i)->((ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("Heart Nano results",results.toString()))).show();
                });
            }catch(Throwable t){problem(t);}
        });
    }
    static final int INK=0xff162f38, TEAL=0xff006b60, BLUE=0xff314da5, PAPER=0xfff3f6f4;
    static final float[] rates={.75f,1f,1.25f,1.5f,1.75f,2f};
    String root;
    EditText editor;
    TextView state;
    Button mic,play,rate,copy,share;
    int speed=1;
    volatile boolean recording,playing,disposed;
    boolean ready,busy;
    int dp(int n){return Math.round(getResources().getDisplayMetrics().density*n);}
    LinearLayout.LayoutParams size(int width,int height,float weight){return new LinearLayout.LayoutParams(width,height,weight);}
    LinearLayout row(LinearLayout col,int height){
        LinearLayout r=new LinearLayout(this);r.setGravity(Gravity.CENTER_VERTICAL);
        col.addView(r,size(-1,dp(height),0));return r;
    }
    GradientDrawable surface(int c,int border){
        GradientDrawable g=new GradientDrawable();g.setColor(c);g.setCornerRadius(dp(15));
        if(border!=0)g.setStroke(dp(1),border);return g;
    }
    TextView label(String s,int px,int color,boolean bold){
        TextView v=new TextView(this);v.setText(s);v.setTextSize(px);v.setTextColor(color);
        if(bold)v.setTypeface(Typeface.DEFAULT_BOLD);return v;
    }
    Button action(LinearLayout r,String text,int bg,View.OnClickListener on){
        Button b=new Button(this);b.setAllCaps(false);b.setText(text);b.setTextSize(15);b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTextColor(bg==0?INK:Color.WHITE);b.setPadding(dp(3),0,dp(3),0);
        b.setBackground(surface(bg==0?0xffdfeae7:bg,0));b.setOnClickListener(on);
        LinearLayout.LayoutParams params=size(0,-1,1);params.setMargins(dp(3),dp(4),dp(3),dp(4));r.addView(b,params);return b;
    }
    void enable(Button b,boolean on){b.setEnabled(on);b.setAlpha(on?1f:.45f);}
    void controls(){
        enable(mic,ready&&(!busy||recording));enable(play,ready&&(!busy||playing));
        clarityToggle.setEnabled(!busy);enable(selector,ready&&!busy);enable(compare,ready&&!busy);enable(rate,!busy);enable(copy,!busy);enable(share,!busy);
        mic.setText(recording?"Finish":"Dictate");play.setText(playing?"Stop":"Read aloud");
        mic.setBackground(surface(recording?0xffad363f:TEAL,0));
        if(busy)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    void ui(Runnable r){runOnUiThread(()->{if(!disposed)r.run();});}
    void done(String s){checking=busy=recording=playing=false;controls();state.setText(s);}
    void problem(Throwable t){String m=t.getMessage();ui(()->done(m==null?t.toString():m));}
    void hide(){((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(editor.getWindowToken(),0);}
    protected void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().setStatusBarColor(PAPER);getWindow().setNavigationBarColor(INK);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        root=new File(getFilesDir(),"offline-v1").getAbsolutePath();
        LinearLayout col=new LinearLayout(this);col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(14),dp(10),dp(14),dp(12));col.setBackgroundColor(PAPER);
        LinearLayout top=row(col,46);top.addView(label("SpeechVoice",26,INK,true),size(0,-2,1));
        top.addView(label("●  Offline",13,TEAL,true));
        state=label("Preparing offline models…",14,0xff425d65,false);
        state.setGravity(Gravity.CENTER_VERTICAL);state.setPadding(dp(3),0,dp(3),0);state.setMaxLines(2);
        col.addView(state,size(-1,dp(48),0));
        editor=new EditText(this);editor.setGravity(Gravity.TOP|Gravity.START);editor.setTextSize(19);editor.setTextColor(INK);
        editor.setHintTextColor(0xff657c83);editor.setHint("Tap Dictate, speak, then tap Finish.\n\nOr paste text here to hear Heart Nano.");
        editor.setBackground(surface(Color.WHITE,0xffcddbd8));editor.setPadding(dp(16),dp(14),dp(16),dp(14));
        editor.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_MULTI_LINE|InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        editor.setId(100);editor.setVerticalScrollBarEnabled(true);editor.setLineSpacing(0,1.14f);
        editor.setSaveEnabled(false);
        col.addView(editor,size(-1,0,1));
        final LinearLayout tools=row(col,54);
        copy=action(tools,"Copy",0,v->{
            String s=editor.getText().toString();if(s.isEmpty())return;
            ((ClipboardManager)getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("SpeechVoice",s));
            state.setText("Text copied");});
        share=action(tools,"Share",0,v->{
            if(editor.length()>0)startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT,editor.getText().toString()),"Share text"));});
        Button clear=action(tools,"Clear",0,v->{
            if(!busy&&editor.length()>0)new AlertDialog.Builder(this).setMessage("Clear all text?").setNegativeButton("Cancel",null).setPositiveButton("Clear",(d,i)->editor.setText("")).show();});
        LinearLayout voice=row(col,54);
        LinearLayout modes=row(col,52);
        selector=action(modes,"cpu-neon  ▾",0,v->chooseEngine());
        selector.setLayoutParams(new LinearLayout.LayoutParams(0,dp(44),1.85f));
        compare=action(modes,"Compare",0,v->benchmark());
        voice.addView(label("Heart Nano",15,INK,true),size(0,-2,1.35f));
        clarity=getPreferences(0).getBoolean("clarityEnabled",true);
        clarityToggle=new Switch(this);
        clarityToggle.setText("Clarity");
        clarityToggle.setTextColor(INK);
        clarityToggle.setTextSize(14);
        clarityToggle.setSwitchPadding(dp(6));
        clarityToggle.setPadding(dp(2),0,dp(10),0);
        clarityToggle.setChecked(clarity);
        clarityToggle.setOnCheckedChangeListener((button,on)->{
            clarity=on;
            getPreferences(0).edit().putBoolean("clarityEnabled",on).apply();
            state.setText(on?"Clarity on  ·  Treble boost and volume leveling":"Clarity off  ·  Original Heart Nano sound");
        });
        voice.addView(clarityToggle,size(-2,dp(48),0));
        speed=getPreferences(0).getInt("speed",1);
        String[] choices={"0.75×","1×","1.25×","1.5×","1.75×","2×"};
        rate=action(voice,choices[speed]+"  ▾",0,v->new AlertDialog.Builder(this).setTitle("Reading speed")
            .setSingleChoiceItems(choices,speed,(dlg,i)->{speed=i;rate.setText(choices[i]+"  ▾");getPreferences(0).edit().putInt("speed",i).apply();dlg.dismiss();}).show());
        LinearLayout actions=row(col,66);
        mic=action(actions,"Dictate",TEAL,v->{hide();if(recording){recording=false;controls();state.setText("Transcribing…");}
            else if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},10);
            else record();});
        play=action(actions,"Read aloud",BLUE,v->{hide();if(playing){playing=false;state.setText("Stopping…");controls();}else read();});
        col.addOnLayoutChangeListener((v,l,t,r,bottom,ol,ot,or,ob)->{
            boolean shortView=bottom-t<dp(485);
            tools.setVisibility(shortView?View.GONE:View.VISIBLE);
            modes.setVisibility(shortView?View.GONE:View.VISIBLE);
            voice.setVisibility(shortView?View.GONE:View.VISIBLE);
            top.setVisibility(shortView?View.GONE:View.VISIBLE);
        });
        setContentView(col);controls();
        if(b==null&&Intent.ACTION_SEND.equals(getIntent().getAction())){
            CharSequence t=getIntent().getCharSequenceExtra(Intent.EXTRA_TEXT);if(t!=null)editor.setText(t.toString());}
        worker.execute(()->{
            try{
                for(String f:new String[]{"nano.bin","nemo8.tnm","nemo_lm.tlm","model.int8.onnx","bpe.vocab","espeak-ng-data/phondata","espeak-ng-data/phonindex","espeak-ng-data/phontab","espeak-ng-data/intonations","espeak-ng-data/en_dict","espeak-ng-data/lang/gmw/en","espeak-ng-data/lang/gmw/en-US"})unpack(f);
                System.loadLibrary("onnxruntime");System.loadLibrary("sherpa-onnx-c-api");System.loadLibrary("chip");
                featuresMask=features();
                boolean dot=(featuresMask&1)!=0;
                try{System.loadLibrary(dot?"speechdot":"speech");}
                catch(UnsatisfiedLinkError error){if(!dot)throw error;System.loadLibrary("speech");dot=false;}
                oido=dot?"Oido DOTPROD":"Oido NEON";
                ui(()->{int saved=getPreferences(0).getInt("heartMode",0);
                    for(int id:supported())if(id==saved)engine=id;
                    refreshSelector();ready=true;done(oido+"  ·  English");});
                // Same executor as dictation and playback. No microphone, file recording or audio output.
                try { warm(root,getApplicationInfo().nativeLibraryDir+"/libespeak-ng.so"); }
                catch(IllegalStateException ignored) { /* Report a failure when the affected engine is used. */ }
            }catch(Throwable t){problem(t);}
        });
    }
    void unpack(String name)throws IOException{
        File file=new File(root,name);if(file.isFile()&&file.length()>0)return;
        file.getParentFile().mkdirs();File temp=new File(file+".tmp");
        try(InputStream in=getAssets().open(name);FileOutputStream out=new FileOutputStream(temp)){
            byte[] buf=new byte[65536];int n;while((n=in.read(buf))!=-1)out.write(buf,0,n);}
        if(!temp.renameTo(file))throw new IOException("Unable to install "+name);
    }
    public void onRequestPermissionsResult(int req,String[] perms,int[] grant){
        super.onRequestPermissionsResult(req,perms,grant);
        if(req==10&&grant.length>0&&grant[0]==PackageManager.PERMISSION_GRANTED&&!busy)record();
        else state.setText("Allow microphone access to dictate.");
    }
    void record(){
        busy=recording=true;controls();state.setText("Listening…   0:00 / 1:00");
        worker.execute(()->{
            AudioRecord a=null;
            try{
                int min=AudioRecord.getMinBufferSize(16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT);
                a=new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION,16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,Math.max(16384,min));
                if(a.getState()!=AudioRecord.STATE_INITIALIZED)throw new IOException("Microphone unavailable.");
                short[] data=new short[16000*60];int n=0,last=0;
                a.startRecording();
                if(a.getRecordingState()!=AudioRecord.RECORDSTATE_RECORDING)throw new IOException("Could not start recording.");
                while(recording&&n<data.length&&!disposed){
                    int got=a.read(data,n,Math.min(1600,data.length-n));if(got<=0)throw new IOException("Microphone interrupted.");
                    n+=got;if(n/16000!=last){last=n/16000;final int sec=last;ui(()->{if(recording)state.setText(String.format(Locale.US,"Listening…   %d:%02d / 1:00",sec/60,sec%60));});}
                }
                a.stop();a.release();a=null;
                if(disposed)return;
                ui(()->{recording=false;controls();state.setText("Transcribing…");});
                if(n<3200)throw new IOException("Recording too short. Try again.");
                short[] utterance=Arrays.copyOf(data,n);
                long asrStart=System.nanoTime();
                String result=transcribe(root,utterance).trim();
                final String timing=String.format(Locale.US,"%s  ·  %.1f s in %.0f ms",oido,n/16000.0,(System.nanoTime()-asrStart)/1e6);
                ui(()->{if(!result.isEmpty()){if(editor.length()>0)editor.append("\n");editor.append(result);editor.setSelection(editor.length());}
                    done(result.isEmpty()?"No speech detected. Try again.":timing);});
            }catch(Throwable t){problem(t);}finally{if(a!=null)a.release();}
        });
    }
    void read(){
        int a=editor.getSelectionStart(),b=editor.getSelectionEnd();String text=editor.getText().toString();
        if(a>=0&&b>=0&&a!=b)text=text.substring(Math.min(a,b),Math.max(a,b));
        final String passage=text.trim().replaceAll("\\s+"," ");
        if(passage.isEmpty()){state.setText("Enter or dictate some text first.");return;}
        playing=busy=true;controls();state.setText("Preparing Heart Nano…");
        worker.execute(()->{
            AudioTrack track=null;
            try{
                int min=AudioTrack.getMinBufferSize(24000,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT);
                track=new AudioTrack(AudioManager.STREAM_MUSIC,24000,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT,Math.max(24000,2*min),AudioTrack.MODE_STREAM);
                if(track.getState()!=AudioTrack.STATE_INITIALIZED)throw new IOException("Speaker unavailable.");
                track.setPlaybackParams(new PlaybackParams().setPitch(1f).setSpeed(rates[speed]));
                int frames=0;long synthesisNs=0;String rest=passage;
                while(!rest.isEmpty()&&playing&&!disposed){
                    int n=Math.min(rest.length(),110);
                    if(n<rest.length()){
                        int cut=0;for(int i=n-1;i>=20;--i)if(".?!;:".indexOf(rest.charAt(i))>=0){cut=i+1;break;}
                        if(cut==0)cut=rest.lastIndexOf(' ',n-1);if(cut>0)n=cut;
                    }
                    String piece=rest.substring(0,n);rest=rest.substring(n).trim();
                    if(!piece.matches(".*[A-Za-z0-9].*"))continue;
                    long start=System.nanoTime();
                    short[] audio=synthesize(root,getApplicationInfo().nativeLibraryDir+"/libespeak-ng.so",piece,engine,clarity,frames==0);
                    synthesisNs+=System.nanoTime()-start;
                    if(!playing)break;
                    if(frames==0){track.play();ui(()->state.setText("Reading aloud with Heart Nano"));}
                    for(int off=0;off<audio.length&&playing;){
                        int written=track.write(audio,off,Math.min(2048,audio.length-off));if(written<=0)throw new IOException("Playback interrupted.");
                        off+=written;frames+=written;
                    }
                }
                long deadline=SystemClock.elapsedRealtime()+4000;
                while(playing&&track.getPlaybackHeadPosition()<frames&&SystemClock.elapsedRealtime()<deadline)Thread.sleep(25);
                final String message=!playing?"Stopped":frames==0?"Enter English text to read.":String.format(Locale.US,"%s  ·  %.0f ms synthesis",presets[engine],synthesisNs/1e6);
                ui(()->done(message));
            }catch(Throwable t){problem(t);}finally{if(track!=null){try{track.pause();track.flush();}catch(Exception ignored){}track.release();}}
        });
    }
    protected void onPause(){recording=false;playing=false;super.onPause();}
    protected void onDestroy(){disposed=true;recording=playing=false;super.onDestroy();}
}

