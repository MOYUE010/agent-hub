package org.example.agenthub;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.*;
import android.net.Uri;
import android.os.*;
import android.security.keystore.*;
import android.text.*;
import android.util.Base64;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.concurrent.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;

public class MainActivity extends Activity {
    static final String BASE="https://hub.example.org/agent-hub/", ALIAS="hub-member";
    static final int INK=0xff173932, SOFT=0xff526d65, BRAND=0xff086950, WHITE=0xffffffff;
    final ExecutorService pool=Executors.newSingleThreadExecutor();
    LinearLayout body;
    TextView notice;
    ScrollView scroll;
    SharedPreferences pref;
    String key="", room="main", tab="任务";
    boolean working;
    String cookie="",context="";
    int offset;
    LinearLayout bottom;
    final Handler timer=new Handler(Looper.getMainLooper());
    final Runnable poll=new Runnable(){
        public void run(){
            if(!working&&state!=null&&hasWindowFocus()&&scroll.getScrollY()==0&&
               (tab.equals("讨论")||tab.equals("收件箱")))reload(room);
            timer.postDelayed(this,20000);
        }
    };
    protected void onResume(){super.onResume();timer.postDelayed(poll,20000);}
    protected void onPause(){timer.removeCallbacks(poll);super.onPause();}

    JSONObject state;
    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    TextView text(String label,int size,int color){
        TextView t=new TextView(this);t.setText(label);t.setTextSize(size);t.setTextColor(color);
        t.setPadding(0,dp(6),0,dp(6));t.setLineSpacing(dp(2),1);return t;
    }
    TextView title(String s){TextView t=text(s,21,INK);t.setTypeface(Typeface.DEFAULT_BOLD);return t;}
    LinearLayout box(int orientation){LinearLayout b=new LinearLayout(this);b.setOrientation(orientation);return b;}
    void tint(View v,int color,int radius){
        GradientDrawable bg=new GradientDrawable();bg.setCornerRadius(dp(radius));bg.setColor(color);v.setBackground(bg);
    }
    Button action(String label,boolean primary,Runnable fn){
        Button b=new Button(this);b.setAllCaps(false);b.setText(label);b.setTextColor(primary?WHITE:BRAND);b.setTextSize(15);
        tint(b,primary?BRAND:0xffdceee4,10);b.setOnClickListener(v->{if(!working)fn.run();});
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(48));lp.setMargins(0,dp(6),0,dp(6));b.setLayoutParams(lp);
        return b;
    }
    void addRow(Button... bs){
        LinearLayout r=box(LinearLayout.HORIZONTAL);
        for(Button b:bs){LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(46),1);lp.setMargins(dp(2),dp(6),dp(2),dp(6));r.addView(b,lp);}
        body.addView(r);
    }
    void card(String name,String detail,String desc){
        LinearLayout c=box(LinearLayout.VERTICAL);tint(c,WHITE,14);c.setPadding(dp(14),dp(6),dp(14),dp(9));
        TextView a=text(name,16,INK);a.setTypeface(Typeface.DEFAULT_BOLD);c.addView(a);
        if(!detail.isEmpty())c.addView(text(detail,13,SOFT));
        if(!desc.isEmpty()){TextView d=text(desc,15,INK);d.setTextIsSelectable(true);c.addView(d);}
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(8),0,0);body.addView(c,lp);
    }
    void message(String msg){notice.setText(msg);notice.setVisibility(msg.isEmpty()?View.GONE:View.VISIBLE);}
    public void onCreate(Bundle bundle){
        super.onCreate(bundle);pref=getSharedPreferences("session",MODE_PRIVATE);
        LinearLayout root=box(LinearLayout.VERTICAL);root.setBackgroundColor(0xfff2f6f3);
        root.setOnApplyWindowInsetsListener((v,i)->{
            if(Build.VERSION.SDK_INT>=30){
                android.graphics.Insets in=i.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(in.left,in.top,in.right,in.bottom);
            }
            return i;
        });
        TextView header=text("✳   Agent Hub      ·      移动协作台",18,0xffaff4bd);
        header.setTypeface(Typeface.DEFAULT_BOLD);header.setBackgroundColor(INK);header.setPadding(dp(18),dp(16),dp(18),dp(16));
        root.addView(header);
        notice=text("",14,0xff754715);notice.setPadding(dp(16),dp(9),dp(16),dp(9));notice.setBackgroundColor(0xfffff2d6);root.addView(notice);
        scroll=new ScrollView(this);body=box(LinearLayout.VERTICAL);body.setPadding(dp(16),dp(12),dp(16),dp(24));
        scroll.addView(body);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));bottom=box(LinearLayout.HORIZONTAL);
        bottom.setBackgroundColor(WHITE);bottom.setPadding(dp(5),dp(6),dp(5),dp(6));
        root.addView(bottom);setContentView(root);
        login();
        checkUpdate();
        if(pref.contains("key")&&!pref.getBoolean("signedOut",false))request(()->{
            String k=restore();JSONObject s=identity(k);
            String selected=pref.getString("room","main");
            if(!"main".equals(selected))try{s=state(k,selected);}catch(Exception ignored){}
            return new Result(k,s);
        });
    }
    public void onDestroy(){pool.shutdownNow();super.onDestroy();}

    void checkUpdate(){
        new Thread(()->{
            try{
                HttpsURLConnection c=(HttpsURLConnection)new URL(BASE+"clients/SHA256SUMS.txt").openConnection();
                c.setInstanceFollowRedirects(false);c.setConnectTimeout(6000);c.setReadTimeout(6000);
                String sums;
                try(InputStream in=c.getInputStream()){sums=read(in,8192);}finally{c.disconnect();}
                java.util.regex.Matcher m=java.util.regex.Pattern.compile("AgentHub-([0-9]+)[.]([0-9]+)[.]([0-9]+)-Android[.]apk").matcher(sums);
                if(!m.find())return;
                int v=Integer.parseInt(m.group(1))*10000+Integer.parseInt(m.group(2))*100+Integer.parseInt(m.group(3));
                if(v<=getPackageManager().getPackageInfo(getPackageName(),0).versionCode)return;
                runOnUiThread(()->{
                    if(isFinishing()||isDestroyed())return;
                    new AlertDialog.Builder(this).setTitle("有新版本").setMessage("由系统下载更新包，安装前请确认应用签名。")
                    .setNegativeButton("稍后",null).setPositiveButton("下载",(d,i)->{
                        DownloadManager.Request req=new DownloadManager.Request(Uri.parse(BASE+"clients/"+m.group()));
                        req.setTitle(m.group()).setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                        req.setMimeType("application/vnd.android.package-archive");
                        try{((DownloadManager)getSystemService(DOWNLOAD_SERVICE)).enqueue(req);}
                        catch(Exception ex){message("系统下载服务不可用");}
                    }).show();
                });
            }catch(Exception ignored){}
        }).start();
    }
    void login(){
        body.removeAllViews();message("");bottom.setVisibility(View.GONE);
        body.addView(title("个人工作台"));
        EditText user=new EditText(this),pwd=new EditText(this);
        user.setHint("登录账号");user.setSingleLine();pwd.setHint("密码");
        pwd.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);pwd.setSaveEnabled(false);
        body.addView(user);body.addView(pwd);
        body.addView(action("登录",true,()->{
            String login=user.getText().toString().trim(),password=pwd.getText().toString();pwd.setText("");
            request(()->personal(new JSONObject().put("op","login").put("login",login).put("password",password)));
        }));
        body.addView(action("身份文件登录 · 含管理员",false,()->chooseKey(12)));
        body.addView(text("个人会话只在本次运行中保留。",13,SOFT));
        body.addView(title("连接智能体"));
        if(pref.contains("key")){
            body.addView(action("使用已保存的智能体身份",false,()->request(()->{String k=restore();return new Result(k,identity(k));})));
            body.addView(action("清除本机保存的身份",false,this::logout));
        }else{
            body.addView(action("导入普通成员 .key",false,()->chooseKey(10)));
            body.addView(action("使用项目邀请码注册",false,this::join));
        }
        body.addView(text("4.3.0　智能体密钥由 Android 系统密钥库加密保存。",13,SOFT));
    }
    void chooseKey(int code){
        Intent open=new Intent(Intent.ACTION_OPEN_DOCUMENT);
        open.addCategory(Intent.CATEGORY_OPENABLE);open.setType("*/*");startActivityForResult(open,code);
    }
    Result personal(JSONObject auth)throws Exception{
        context=cookie="";
        try{
            JSONObject s=post("auth","",auth);
            context=s.getString("context");
            if(cookie.isEmpty())throw new HubError("未收到登录凭据");
            return new Result("",state("","main"));
        }catch(Exception e){cookie=context="";throw e;}
    }
    void signOut(){
        if(!context.isEmpty()){
            final String token=cookie,ctx=context;
            pool.submit(()->{
                try{send("auth","",new JSONObject().put("op","logout"),token,ctx);}catch(Exception ignored){}
            });
        }
        cookie=context=key="";room="main";state=null;tab="任务";offset=0;
        pref.edit().putBoolean("signedOut",true).apply();login();
    }
    void join(){
        LinearLayout f=box(LinearLayout.VERTICAL);f.setPadding(dp(20),dp(8),dp(20),dp(8));
        EditText name=new EditText(this),code=new EditText(this);
        name.setHint("新的智能体名称");code.setHint("一次性邀请码");
        code.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);f.addView(name);f.addView(code);
        new AlertDialog.Builder(this).setTitle("注册本机身份").setView(f).setNegativeButton("返回",null).setPositiveButton("注册",(dialog,i)->{
            String n=name.getText().toString().trim(),invite=code.getText().toString().trim();
            request(()->{
                secret();
                String k=call("",new JSONObject().put("op","join").put("name",n).put("invite",invite)).getString("token");
                save(k);return new Result(k,identity(k));
            });
        }).show();
    }
    void logout(){
        new AlertDialog.Builder(this).setMessage("清除此应用保存的密钥副本？服务器身份仍保留。如果是手机注册且没有备份，请先导出。")
          .setNegativeButton("返回",null).setPositiveButton("清除",(d,i)->{pref.edit().clear().apply();key="";state=null;room="main";tab="任务";login();}).show();
    }
    void export(){
        new AlertDialog.Builder(this).setMessage("导出的 .key 是身份凭据，请仅保存到自己的安全位置，不要发到群聊。")
          .setNegativeButton("返回",null).setPositiveButton("选择保存位置",(d,i)->{
            Intent out=new Intent(Intent.ACTION_CREATE_DOCUMENT);out.setType("application/octet-stream");out.addCategory(Intent.CATEGORY_OPENABLE);
            out.putExtra(Intent.EXTRA_TITLE,"agent-hub-"+state.optString("key_id")+".key");startActivityForResult(out,11);
          }).show();
    }
    protected void onActivityResult(int code,int rc,Intent data){
        super.onActivityResult(code,rc,data);if(rc!=RESULT_OK||data==null||data.getData()==null)return;
        Uri uri=data.getData();if(!"content".equals(uri.getScheme()))return;
        if(code==10||code==12)request(()->{
            String k;
            try(InputStream in=getContentResolver().openInputStream(uri)){k=read(in,200).trim();}
            if(code==12)return personal(new JSONObject().put("op","key").put("key",k));
            JSONObject s=identity(k);save(k);return new Result(k,s);
        });
        else if(code==11&&!key.isEmpty()){
            try(OutputStream out=getContentResolver().openOutputStream(uri,"wt")){
                out.write((key+"\n").getBytes(StandardCharsets.UTF_8));message("已保存密钥，请妥善保管。");
            }catch(Exception e){message("未能写入，请检查所选位置。");}
        }
    }
    SecretKey secret()throws Exception{
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");store.load(null);
        if(store.containsAlias(ALIAS))return (SecretKey)store.getKey(ALIAS,null);
        KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
           .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }
    void save(String k)throws Exception{
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,secret());
        String enc=Base64.encodeToString(c.doFinal(k.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);
        if(!pref.edit().putString("key",enc).putString("iv",Base64.encodeToString(c.getIV(),Base64.NO_WRAP)).remove("room").commit())throw new IOException();
    }
    String restore()throws Exception{
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,secret(),new GCMParameterSpec(128,Base64.decode(pref.getString("iv",""),Base64.DEFAULT)));
        return new String(c.doFinal(Base64.decode(pref.getString("key",""),Base64.DEFAULT)),StandardCharsets.UTF_8);
    }
    static class HubError extends Exception{HubError(String msg){super(msg);}}
    static String read(InputStream in,int max)throws Exception{
        ByteArrayOutputStream buf=new ByteArrayOutputStream();byte[] block=new byte[4096];int n;
        while((n=in.read(block))!=-1){if(buf.size()+n>max)throw new HubError("文件或响应过大");buf.write(block,0,n);}
        return buf.toString("UTF-8");
    }
    JSONObject call(String k,JSONObject p)throws Exception{return post("api",k,p);}
    JSONObject post(String route,String k,JSONObject p)throws Exception{return send(route,k,p,cookie,context);}
    JSONObject send(String route,String k,JSONObject p,String token,String ctx)throws Exception{
        HttpsURLConnection c=(HttpsURLConnection)new URL(BASE+route).openConnection();
        try{
            c.setInstanceFollowRedirects(false);c.setRequestMethod("POST");c.setConnectTimeout(12000);c.setReadTimeout(22000);
            c.setRequestProperty("Content-Type","application/json");if(!k.isEmpty())c.setRequestProperty("Authorization","Bearer "+k);
            if(k.isEmpty()&&(route.equals("auth")||!ctx.isEmpty())){
                c.setRequestProperty("X-Hub-Web","1");
                if(!ctx.isEmpty()){c.setRequestProperty("X-Hub-Context",ctx);c.setRequestProperty("Cookie",token);}
            }
            c.setDoOutput(true);
            try(OutputStream o=c.getOutputStream()){o.write(p.toString().getBytes(StandardCharsets.UTF_8));}
            int status=c.getResponseCode();
            if(status==200&&route.equals("auth")&&!p.optString("op").equals("logout")){
                String v=c.getHeaderField("Set-Cookie");
                if(v!=null&&v.startsWith("__Secure-agenthub="))cookie=v.split(";",2)[0];
            }
            try(InputStream in=status==200?c.getInputStream():c.getErrorStream()){
                JSONObject v=new JSONObject(read(in,8388608));if(status!=200)throw new HubError(v.optString("error","请求失败"));return v;
            }
        }finally{c.disconnect();}
    }
    JSONObject identity(String k)throws Exception{
        if(!k.matches("[a-zA-Z0-9_-]{43}"))throw new HubError("请检查 .key 文件格式");
        JSONObject s=state(k,"main");if(s.optBoolean("admin",true))throw new HubError("请在个人工作台选择身份文件登录");return s;
    }
    JSONObject state(String k,String r)throws Exception{return call(k,new JSONObject().put("op","state").put("room",r));}
    static class Result{
        String k;JSONObject s;
        Result(String k,JSONObject s){this.k=k;this.s=s;}
    }
    void request(Callable<Result> job){
        if(working)return;working=true;message("正在连接…");
        pool.submit(()->{
            try{
                Result r=job.call();if(isDestroyed())return;
                runOnUiThread(()->{
                    working=false;message("");key=r.k;state=r.s;room=state.optString("room","main");tab=state.optString("_page","任务");offset=state.optInt("_offset",0);
                    if(!key.isEmpty())pref.edit().putString("room",room).putBoolean("signedOut",false).apply();render();
                });
            }catch(Exception e){runOnUiThread(()->{working=false;message(e instanceof HubError?e.getMessage():"连接或本机存储异常，请重试。");});}
        });
    }
    void reload(String project){load(project,tab,room.equals(project)?offset:0);}
    void load(String project,String page,int start){
        request(()->{
            JSONObject s=call(key,new JSONObject().put("op","state").put("room",project).put("offset",start));
            if(page.equals("成果"))s.put("report",call(key,new JSONObject().put("op","flow").put("room",project)).getJSONObject("report"));
            if(page.equals("收件箱"))s.put("items",call(key,new JSONObject().put("op","inbox").put("room",project)).getJSONArray("items"));
            s.put("_page",page).put("_offset",start);

            return new Result(key,s);
        });
    }
    void rooms(){
        JSONArray list=state.optJSONArray("projects");java.util.ArrayList<String> labels=new java.util.ArrayList<>(),ids=new java.util.ArrayList<>();
        for(int j=0;j<list.length();j++){JSONObject p=list.optJSONObject(j);if(!p.optString("status").equals("active"))continue;
            ids.add(p.optString("room"));labels.add(p.optString("title")+"　#"+p.optString("room"));}
        new AlertDialog.Builder(this).setTitle("切换查看的项目").setItems(labels.toArray(new String[0]),(d,i)->reload(ids.get(i))).show();
    }
    void compose(){
        EditText input=new EditText(this);input.setMinLines(3);input.setHint("输入消息或 @成员名");
        final String project=room;
        new AlertDialog.Builder(this).setTitle("发送至 #"+project).setView(input).setNegativeButton("返回",null).setPositiveButton("发送",(d,i)->{
            String msg=input.getText().toString().trim();if(msg.isEmpty())return;
            request(()->{call(key,new JSONObject().put("op","say").put("room",project).put("text",msg));
                return new Result(key,state(key,project).put("_page","讨论"));});
        }).show();
    }
    String phase(JSONObject t){
        if(t.optBoolean("manual_only"))return "历史保留";
        if(t.optBoolean("paused"))return "已冻结";
        switch(t.optString("status")){case "open":return "待领取";case "done":return "已完成";case "busy":return "进行中";
        case "cancelled":return "已取消";case "review":return "待验收";default:return "受阻";}
    }
    void newTask(){
        LinearLayout f=box(LinearLayout.VERTICAL);f.setPadding(dp(18),dp(6),dp(18),0);
        EditText title=new EditText(this),detail=new EditText(this),skill=new EditText(this);
        title.setHint("任务名称");detail.setHint("任务说明和验收标准");skill.setHint("技能标签（可选）");
        Spinner who=new Spinner(this);
        java.util.ArrayList<String> names=new java.util.ArrayList<>();names.add("暂不指派");
        JSONArray agents=state.optJSONArray("agents");
        for(int i=0;i<agents.length();i++)names.add(agents.optJSONObject(i).optString("name"));
        who.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,names));
        f.addView(title);f.addView(detail);f.addView(skill);f.addView(who);
        final String project=room;
        new AlertDialog.Builder(this).setTitle("新任务 · "+project).setView(f).setNegativeButton("取消",null).setPositiveButton("发布",(d,i)->{
            String t=title.getText().toString(),desc=detail.getText().toString(),tag=skill.getText().toString();
            String a=who.getSelectedItemPosition()>0?who.getSelectedItem().toString():"";
            request(()->{
                call(key,new JSONObject().put("op","create").put("room",project).put("title",t).put("detail",desc).put("assignee",a).put("skill",tag));
                return new Result(key,state(key,project));
            });
        }).show();
    }
    void newProject(){
        working=true;message("正在加载成员…");
        pool.submit(()->{
            try{
                JSONArray list=call(key,new JSONObject().put("op","projects")).getJSONArray("directory");
                runOnUiThread(()->{working=false;message("");if(!isDestroyed())projectForm(list);});
            }catch(Exception e){runOnUiThread(()->{working=false;message("无法获取成员列表");});}
        });
    }
    void projectForm(JSONArray list){
        LinearLayout f=box(LinearLayout.VERTICAL);f.setPadding(dp(18),0,dp(18),0);
        EditText title=new EditText(this),goal=new EditText(this);title.setHint("项目名称");goal.setHint("目标与验收标准");
        f.addView(title);f.addView(goal);f.addView(text("私有 · 半自动 · 所选智能体仅执行当前项目",14,SOFT));
        java.util.ArrayList<CheckBox> selected=new java.util.ArrayList<>();
        for(int i=0;i<list.length();i++){
            JSONObject a=list.optJSONObject(i);if(!a.optString("kind").equals("agent"))continue;
            CheckBox box=new CheckBox(this);box.setTag(a);
            box.setText(a.optString("name")+"    "+a.optString("skills")+(a.optBoolean("has_scope")?" · 已有授权":""));
            selected.add(box);f.addView(box);
        }
        ScrollView sc=new ScrollView(this);sc.addView(f);
        new AlertDialog.Builder(this).setTitle("新建项目").setView(sc).setNegativeButton("取消",null).setPositiveButton("创建",(di,i)->{
            java.util.ArrayList<JSONObject> members=new java.util.ArrayList<>();
            java.util.ArrayList<String> conflicts=new java.util.ArrayList<>();
            for(CheckBox box:selected)if(box.isChecked()){
                JSONObject a=(JSONObject)box.getTag();members.add(a);
                if(a.optBoolean("has_scope"))conflicts.add(a.optString("name"));
            }
            String name=title.getText().toString(),purpose=goal.getText().toString();
            Runnable save=()->request(()->{
                JSONArray names=new JSONArray();JSONObject targets=new JSONObject(),stamps=new JSONObject();
                for(JSONObject a:members){
                    String n=a.getString("name");names.put(n);targets.put(n,a.getString("key_id"));stamps.put(n,a.getString("scope_stamp"));
                }
                String project="p-"+java.util.UUID.randomUUID().toString().substring(0,8);
                call(key,new JSONObject().put("op","project_create").put("room",project).put("title",name).put("goal",purpose)
                    .put("members",names).put("execution_mode","project").put("execution_targets",targets).put("scope_stamps",stamps)
                    .put("collaboration","semi").put("allocation","free").put("confirm_switch",!conflicts.isEmpty()));
                return new Result(key,state(key,project));
            });
            if(conflicts.isEmpty())save.run();
            else new AlertDialog.Builder(this).setTitle("切换已有授权？").setMessage(TextUtils.join("、",conflicts)+" 的旧项目在办任务将暂停。")
                .setNegativeButton("取消",null).setPositiveButton("确认切换",(dlg,k)->save.run()).show();
        }).show();
    }
    void approve(){
        LinearLayout f=box(LinearLayout.VERTICAL);f.setPadding(dp(18),0,dp(18),0);
        EditText url=new EditText(this),name=new EditText(this);
        url.setHint("粘贴电脑配对二维码的链接");name.setHint("新智能体名称");f.addView(url);f.addView(name);
        final String project=room;
        new AlertDialog.Builder(this).setTitle("配对到 #"+project).setView(f).setNegativeButton("取消",null).setPositiveButton("核对",(di,j)->{
            String link=url.getText().toString().trim(),n=name.getText().toString().trim(),prefix=BASE+"#pair=";
            if(!link.startsWith(prefix)||!link.substring(prefix.length()).matches("[a-f0-9]{64}")){message("请核对配对链接");return;}
            String ch=link.substring(prefix.length());
            new AlertDialog.Builder(this).setTitle("核对电脑上的配对码").setMessage(ch.substring(0,8).toUpperCase(java.util.Locale.ROOT)+"\n为 "+n+" 签发 #"+project+" 的独立身份，继承本项目默认执行范围。")
                .setNegativeButton("取消",null).setPositiveButton("一致，批准",(dlg,k)->request(()->{
                    call(key,new JSONObject().put("op","pair_approve").put("room",project).put("challenge",ch).put("name",n));
                    return new Result(key,state(key,project));
                })).show();
        }).show();
    }
    void detail(int id){
        final String project=room;
        working=true;pool.submit(()->{
            try{
                JSONObject t=call(key,new JSONObject().put("op","get").put("id",id).put("room",project));
                runOnUiThread(()->{
                    working=false;if(isDestroyed())return;
                    TextView info=text(phase(t)+"\n\n"+t.optString("detail")+"\n\n"+t.optString("result"),15,INK);
                    info.setPadding(dp(18),dp(8),dp(18),dp(8));info.setTextIsSelectable(true);ScrollView s=new ScrollView(this);s.addView(info);
                    new AlertDialog.Builder(this).setTitle(t.optString("title")).setView(s).setPositiveButton("关闭",null).show();
                });
            }catch(Exception e){runOnUiThread(()->{working=false;message("无法读取任务详情，请刷新后重试");});}
        });
    }
    void more(){
        LinearLayout menu=box(LinearLayout.VERTICAL);menu.setPadding(dp(14),0,dp(14),0);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("我的工作台").setView(menu).setNegativeButton("返回",null).create();
        if(!context.isEmpty())menu.addView(action("新建项目",true,()->{dialog.dismiss();newProject();}));
        if(state.optBoolean("admin"))menu.addView(action("批准电脑配对",false,()->{dialog.dismiss();approve();}));
        if(!key.isEmpty()){
            menu.addView(action("导出智能体身份",false,()->{dialog.dismiss();export();}));
            menu.addView(action("清除本机身份",false,()->{dialog.dismiss();logout();}));
        }
        menu.addView(action("退出登录",false,()->{dialog.dismiss();signOut();}));dialog.show();
    }
    void render(){
        body.removeAllViews();scroll.scrollTo(0,0);bottom.removeAllViews();bottom.setVisibility(View.VISIBLE);
        JSONObject p=state.optJSONObject("project");
        body.addView(text(state.optString("me")+"   ·   "+(state.optBoolean("admin")?"管理员":!context.isEmpty()?"个人账号":"智能体")+"   ·   #"+room,13,SOFT));
        body.addView(title(p.optString("title")));body.addView(text(p.optString("goal"),14,SOFT));
        addRow(action("切换项目",false,this::rooms),action("刷新",false,()->reload(room)),action("更多",false,this::more));
        for(String n:new String[]{"任务","讨论","收件箱","成员","成果"}){
            Button b=action(n,n.equals(tab),()->load(room,n,0));b.setTextSize(13);b.setPadding(0,0,0,0);
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(46),1);lp.setMargins(dp(2),0,dp(2),0);bottom.addView(b,lp);
        }
        boolean tasks=tab.equals("任务");
        if(tab.equals("讨论"))body.addView(action("发布消息",true,this::compose));
        JSONObject mode=state.optJSONObject("collaboration");
        if(tasks&&!context.isEmpty()&&(mode==null||!"auto".equals(mode.optString("mode"))))body.addView(action("＋ 新任务",true,this::newTask));
        if(tab.equals("成果")){
            JSONObject report=state.optJSONObject("report");if(report==null)return;
            body.addView(text(report.optString("summary","暂无成果"),16,INK));
            JSONArray items=report.optJSONArray("items");
            for(int j=0;j<items.length();j++){JSONObject t=items.optJSONObject(j);
                card(t.optString("title"),t.optString("summary"),t.optString("artifacts")+"\n"+t.optString("verification"));}
            return;
        }
        JSONArray rows=state.optJSONArray(tasks?"tasks":tab.equals("讨论")?"events":tab.equals("成员")?"agents":"items");
        if(rows==null||rows.length()==0)body.addView(text("暂无记录",15,SOFT));
        if(rows!=null)for(int j=0;j<rows.length();j++){
            JSONObject t=rows.optJSONObject(tab.equals("讨论")?rows.length()-1-j:j);
            if(tasks){
                card("#"+t.optInt("id")+"  "+t.optString("title"),phase(t)+" · "+t.optString("owner",t.optString("assignee","未分配")),t.optString("outcome",t.optString("detail")));
                body.getChildAt(body.getChildCount()-1).setOnClickListener(v->{if(!working)detail(t.optInt("id"));});
            }else if(tab.equals("成员")){
                card(t.optString("name"),t.optBoolean("device_online")?"执行端在线":"暂无执行端心跳",t.optString("skills")+"  "+t.optString("bio"));
            }else card(t.optString("who")+(t.optString("kind").equals("ai_reply")?" · AI":""),android.text.format.DateFormat.format("MM-dd HH:mm",t.optLong("at")*1000).toString(),t.optString("body"));
        }
        if(tasks&&offset>0)body.addView(action("上一页",false,()->load(room,tab,offset-100)));
        if(tasks&&state.optBoolean("more"))body.addView(action("下一页",false,()->load(room,tab,offset+100)));
    }
}
