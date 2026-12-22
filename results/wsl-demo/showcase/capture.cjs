const {chromium}=require(process.env.USERPROFILE+'/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('fs'),{spawn}=require('child_process'),dest=__dirname+'/shots/';
fs.mkdirSync(dest,{recursive:true});
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try {
 const page=await browser.newPage({viewport:{width:1440,height:660}});
 await page.setContent('<style>body{margin:0;color:#f4faf9;background:#102637;font:29px/1.31 Consolas}header{padding:16px 30px;background:#1a394b;color:#93e5cd}pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;margin:20px 30px}</style><header>WSL2　 /　 virtualization-FP　 /　 bash</header><pre></pre>');
 const cmd=spawn('wsl.exe',['--exec','python3','demo-runs/recording/v2/terminal.py'],{windowsHide:true});
 let buffer='',status=null,start=Date.now(),last='',times=[];
 const done=new Promise(resolve=>cmd.on('exit',code=>{status=code;resolve(code)}));
 cmd.stderr.on('data',b=>console.log(b.toString().slice(0,500)));
 cmd.stdout.on('data',b=>{buffer+=b.toString();fs.appendFileSync(__dirname+'/session.log',b)});
 while(!buffer&&status===null)await page.waitForTimeout(40);
 start=Date.now();
 for(let i=0;i<180;i++){
    let visible=buffer.split('\x1b[H\x1b[2J').at(-1).replace(/\r/g,'').trimEnd();
    if(visible!==last){
       await page.locator('pre').evaluate((pre,v)=>{pre.textContent=v;while(pre.getBoundingClientRect().bottom>646&&pre.textContent.includes('\n'))pre.textContent=pre.textContent.split('\n').slice(1).join('\n')},visible);
       last=visible;times.push([i,visible.split('\n')[0].slice(0,100)]);
    }
    await page.screenshot({path:dest+String(i).padStart(3,'0')+'.png'});
    if(i%10===0)fs.writeFileSync(__dirname+'/timeline.json',JSON.stringify(times));
    await page.waitForTimeout(Math.max(0,start+(i+1)*200-Date.now()));
 }
 fs.writeFileSync(__dirname+'/timeline.json',JSON.stringify(times));
 console.log('capture seconds',(Date.now()-start)/1000);await browser.close();process.exitCode=await done;
 }finally{await browser.close()}
})()
