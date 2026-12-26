// Loaded only by the Windows host after the shared, standalone HTML has initialized.
;(() => {
 const bridge = window.chrome.webview
 const post = (action,value,extra={}) => bridge.postMessage({action,value,...extra})
 const modesById = ['auto','speed','standard','deep','autonomous']
 const pages = ['模型','推理','语音与控制','画面','技能','记忆','外观','通用','关于']
 const tabs = ['对话','任务','设置']
 const voices = ['deepseek','openai_realtime','gemini_live']
 const skins = ['orb','black','ragdoll','orange-tabby','calico','tuxedo','siamese','dafeiyu']
 const keyboard = ['65','98','108','macbook']
 const message = $('#msg'), log = $('#log'), task = $('#tasks')
 const notice = el('button'); notice.id='notice'
 $('form').before(notice)
 const more = btn('',menu,'')
 more.title='历史与账户'; more.append(svg('list')); more.type='button'
 $('#mic').before(more)
 const attach=btn('＋',()=>post('attach'),'')
 attach.type='button'
 attach.id='attach'
 attach.title='添加图片、PDF、Word、Excel 或文本'
 attach.setAttribute('aria-label',attach.title)
 more.before(attach)
 const tray=el('div','attachments')
 message.before(tray)
 let files=[],reading=false
 function showFiles(){
   tray.replaceChildren()
   attach.disabled=reading
   if(reading)tray.append(el('small','','正在读取附件…'))
   if(files.length)tray.append(el('small','','发送后交给当前模型分析 · 点击文件移除'))
   files.forEach((name,i)=>{
     const b=btn(name+' ×',()=>post('removeFile',i),'pill')
     b.type='button';b.disabled=reading;tray.append(b)
   })
 }
 const originalShow=show, originalChoose=choose, originalRefresh=refresh, originalOpen=openPage
 let current, first=true, lastTurn='', pending=''
 const activeTab=()=>all('section').findIndex(s=>!s.hidden)
 const setConfig=values=>post('save',values)
 function nav(i){
   originalShow(i)
   post('tab',tabs[i])
   if(i===0) message.focus()
 }
 all('nav button').forEach((b,i)=>b.onclick=()=>nav(i))
 $('#drag').onpointerdown=e=>{if(!e.target.closest('button')&&e.button===0)bridge.postMessage('drag')}
 $('#fold').onclick=()=>post('fold',message.value)
 document.onkeydown=e=>{
   if(e.key!=='Escape'||pop.open||e.isComposing)return
   if(current.busy)post('stop')
   else if(activeTab()===2&&page>=0)rootSettings()
   else post('fold',message.value)
 }
 $('#provider').onclick=()=>{nav(2);openPage(0)}
 $('#voice').onclick=$('#mic').onclick=()=>post('voice')
 $('#reset').onclick=()=>{if(current.busy)post('stop');else{message.value='';post('reset')}}
 const prompts=['框选翻译第一段','整理下载文件夹，先列出计划','总结当前网页的主要内容']
 all('#ideas button').forEach((b,i)=>b.onclick=()=>{message.value+=(message.value?' ':'')+prompts[i];message.focus()})
 $('form').onsubmit=e=>{
   e.preventDefault()
   if(reading||(!message.value.trim()&&!files.length))return
   if(files.length&&!message.value.trim())message.value='请分析附件'
   if(message.value.length>16000)return notify('请将要求缩短至 16000 字以内')
   pending=message.value
   post('submit',pending)
 }
 notice.onclick=()=>nav(1)
 function menu(){
   const add=popup('历史与账户')
   add(btn('查看对话历史',()=>post('history'),'row'))
   add(btn('查看账户用量',()=>{post('usage');usage()},'row'))
 }
 function usage(){
   const add=popup('账户用量')
   pop.dataset.usage='yes'
   const values=current.usage||['—','—','—']
   ;['账户余额','本机今日请求','本机今日 Token'].forEach((label,i)=>add(row(label,el('span','mint',values[i]))))
 }
 pop.addEventListener('close',()=>delete pop.dataset.usage)
 function history(rows){
   const add=popup('对话历史')
   if(!rows.length)add(el('p','','还没有对话记录'))
   for(const t of rows.reverse()){
     const b=btn('',()=>{
       const showRow=popup(t.stamp+'  '+t.result)
       showRow(el('p','me',t.prompt))
       showRow(el('p','',[...t.replies,t.detail].filter(Boolean).join('\n')))
       showRow(btn('填入对话框',()=>{pop.close();nav(0);message.value=t.prompt},'pill primary'))
     },'row')
     b.append(el('span','',t.prompt.slice(0,65)),el('small','',t.stamp));add(b)
   }
 }
 function conversation(){
   const v=current
   const key=JSON.stringify([v.turns,v.notice,v.phase])
   if(key!==lastTurn){
     lastTurn=key
     const stick=log.hidden || log.scrollHeight-log.scrollTop-log.clientHeight < 50
     log.replaceChildren()
     for(const t of v.turns){
       log.append(el('p','me',t.prompt))
       if(t.actions.length)log.append(el('small','',t.actions.join(' → ')))
       if(!t.result&&!t.replies.length)log.append(el('p','mint',v.phase||'正在处理…'))
       for(const line of t.replies)log.append(el('p','',line))
       if(t.detail)log.append(el('p','',t.detail))
     }
     if(v.notice)log.append(el('p','mint',v.notice))
     $('#intro').hidden=!!log.childElementCount
     log.hidden=!$('#intro').hidden
     if(stick)requestAnimationFrame(()=>log.scrollTop=log.scrollHeight)
   }
   listening=v.hearing
   $('#mic').classList.toggle('mint',v.live||v.standby)
   $('#mic').replaceChildren(...(v.live||v.standby ? ['关麦'] : [svg('mic')]))
   $('#voice').title=$('#mic').title=v.live||v.standby?'彻底关麦':'开启语音'
   $('#greet').textContent=v.hearing?'正在聆听…':'今天想做点什么？'
   $('#hint').textContent=v.preview?'离线预览 · 不会实际操作电脑':!v.ready?'正在连接本机服务…':v.live?'语音已开启，点击光球关麦':v.standby?'正在等待唤醒词，点击光球关麦':'告诉我你的想法，或直接交给我操作'
   $('#reset').innerHTML=v.busy?'<svg viewBox="0 0 24 24"><rect x="5" y="5" width="14" height="14" rx="3"/></svg>':icon('plus')
   $('#reset').classList.toggle('running',v.busy)
   $('#reset').title=v.busy?'停止任务':'清空当前视图，保留历史'
   message.placeholder=v.busy?'输入下一项任务…':'输入你的要求…'
   const badge=v.plan.pending?'任务等待授权':v.busy?'查看任务进度':v.saved.length?v.saved.length+' 项任务待恢复':''
   notice.textContent=badge
   all('nav button')[1].classList.toggle('dot',!!badge)
   all('nav button')[2].classList.toggle('dot',!!v.newVersion)
 }
 // Task and permission controls always refer to the snapshot that drew them.
 const extra=$('#extra')
 let taskKey=''
 render=()=>{
   if(!current)return
   const v=current, p=v.plan, id=p.task_id
   const key=JSON.stringify([p,v.generation,v.busy,v.shelf,v.queued,v.saved,v.confirm])
   if(taskKey===key)return
   taskKey=key
   const y=task.scrollTop,focus=document.activeElement===extra
   task.replaceChildren()
   if(v.shelf)task.append(el('p','mint',v.shelf))
   if(v.busy||p.goal){
     const list=p.steps||[],done=p.completed||0
     task.append(row(p.status||v.phase,el('small','mint',list.length?done+' / '+list.length:'')))
     task.append(el('h2','',p.goal||v.turns.at(-1)?.prompt||'当前任务'))
     if(p.acceptance)task.append(el('p','mint','验收要求 · '+p.acceptance))
     if(p.screenshots)task.append(el('small','','已登记网页截图 '+p.screenshots+' 张'))
     if(v.busy&&p.pending){
       const answer=allow=>post('permission',allow,{task:id,generation:v.generation})
       task.append(el('p','',p.permission||'操作需要确认'),el('small','mint',p.voice||'请确认本次操作'),row(btn('拒绝',()=>answer(false)),btn('仅允许本次',()=>answer(true),'pill primary')))
     }
     if(list.length){
       const bar=el('progress');bar.max=list.length;bar.value=done
       const ol=el('ol');ol.id='steps'
       list.forEach((s,i)=>{const li=el('li',i===done?'mint':'');li.append(i<done?svg('check'):i===done?svg('star'):String(i+1),s);ol.append(li)})
       task.append(bar,ol)
     }
     for(const change of p.updates||[])task.append(el('p','mint','补充 · '+change))
     if(v.busy&&!p.pending&&id&&!v.preview){
       const amend=()=>{if(extra.value.trim())post('amend',extra.value,{task:id})}
       extra.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)amend()}
       task.append(row(extra,btn('补充要求',amend)),btn('暂存任务',()=>post('pause',null,{task:id})))
     }
   }
   for(const [title,rows] of [['排队中',v.queued],['待恢复',v.saved]]){
     if(rows.length)task.append(el('h2','',title))
     for(const job of rows){
       task.append(el('p','',job.goal))
       if(job.reason)task.append(el('small','',job.reason))
       if(job.review?.length){
         const history=el('details','')
         history.append(el('summary','','查看执行记录'))
         for(const line of job.review)history.append(el('p','',line))
         task.append(history)
       }
       if(job.inflight)task.append(el('p','mint','请先核对上次操作 · '+job.inflight))
       const controls=row(btn('移除',()=>confirmAction('移除任务',job.goal,()=>post('discard',job.id))))
       if(rows===v.saved&&!v.busy)controls.append(btn(job.id===v.confirm?'已核对，确认恢复':'继续执行',()=>post('resume',job.id),'pill primary'))
       task.append(controls)
     }
   }
   if(!task.childElementCount)task.append(el('h2','','暂无任务'),el('p','','在对话中提交任务后，可以在这里查看进度和补充要求。'))
   task.append(btn('返回对话',()=>nav(0),'row'))
   task.scrollTop=p.pending?0:y
   if(focus&&extra.isConnected)extra.focus()
 }
 refresh=()=>{
   originalRefresh()
   if(!current)return
   const c=current.config
   const provider=c.dialect==='deepseek'?(/^https:\/\/api\.deepseek\.com(\/|$)/i.test(c.url)?'DeepSeek':'视觉 HTTP'):c.dialect==='gemini_live'?'Gemini':'OpenAI'
   $('#provider').replaceChildren(provider,svg('down'))
   const summaries=all('.pref small')
   summaries[0].textContent=c.model
   summaries[4].textContent=current.preview?'模拟开关':current.skills.length?current.skills.filter(s=>s.enabled).length+' 项已启用':'管理技能'
   summaries[5].textContent='历史与恢复'
   summaries[8].textContent=current.preview?'离线预览':current.version||'本地开发版'
 }
 choose=i=>{post('mode',modesById[i]);originalChoose(i)}
 openPage=i=>{
   originalOpen(i)
   $('#heading small').textContent=current.preview?'仅本次预览有效':current.saving?'正在保存…':''
   if(i===4&&!current.preview)post('skills')
 }
 function password(label){
   const n=field(current.preview?'预览请勿填写真实密钥':label+' · 留空沿用，本机明文保存','')
   n.type='password';n.readOnly=current.preview;n.autocomplete='new-password'
   return n
 }
 function saveButton(get){
   detail.append(btn('保存并应用',()=>{
     if(current.saving)return
     const data=get()
     if(data)setConfig(data)
   },'row primary'))
 }
 screens[0]=()=>{
   const c=current.config,draft={dialect:voices.indexOf(c.dialect),think:['auto','on','off'].indexOf(c.thinking_mode)}
   const defaults=[['https://api.deepseek.com','deepseek-flash'],
     ['wss://api.openai.com/v1/realtime','gpt-4o-realtime-preview'],
     ['wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent','gemini-2.0-flash-live-001']]
   segment('接口协议',['视觉 HTTP','OpenAI 实时','Gemini 实时'],draft,'dialect',()=>{
     ;[url.value,model.value]=defaults[draft.dialect]
     key.value=''
     think.hidden=thinkTitle.hidden=!!draft.dialect
   })
   const url=field('接口地址',c.url), model=field('模型名称 / ID',c.model),key=password('API Key')
   segment('思考模式',['自动','开启','关闭'],draft,'think')
   const think=detail.lastChild,thinkTitle=think.previousSibling
   think.hidden=thinkTitle.hidden=!!draft.dialect
   saveButton(()=>{
     if(!url.value.trim()||!model.value.trim())return notify('请填写接口地址和模型名称')
     if(url.value.trim()!==c.url&&!key.value.trim()&&!current.preview)return notify('更换接口地址时请同时填写对应的新密钥')
     const data={dialect:voices[draft.dialect],model:model.value.trim(),url:url.value.trim(),token:key.value,thinking_mode:['auto','on','off'][draft.think]}
     key.value='';return data
   })
   detail.append(btn('账户用量',()=>{post('usage');usage()},'row'))
 }
 const voiceprintLabel=()=>current.voiceprintBound?'只听我的声音 · 已启用':'只听我的声音 · 绑定'
 const voiceprint=action=>post('voiceprint',action)
 function enrollment(info){
   const add=popup('只听我的声音')
   // Keyboard clicks have (0,0) coordinates and would trigger backdrop dismissal.
   const action=(label,value,cls='row')=>add(btn(label,e=>{
     e.stopPropagation()
     voiceprint(value)
   },cls))
   pop.dataset.enrolling='yes'
   add(el('small','mint',info.title))
   add(el('p','',info.phrase))
   add(el('p','mint',info.message))
   if(!info.busy){
     if(info.ready){
       action('试说验证','test','row primary')
       action('重新录入','record')
       action(info.confirm?'确认删除':'删除声纹',info.confirm?'confirm':'delete','row warn')
     }else action(info.record,'record','row primary')
   }
   add(el('p','','语音指令已暂停。仅在本机比对，保存加密声纹，不保存录音。回放或多人同时说话可能误触发。'))
   pop.lastChild.textContent=info.busy?'取消并返回':'返回'
 }
 pop.addEventListener('close',()=>{
   if(pop.dataset.enrolling){
     delete pop.dataset.enrolling
     voiceprint('back')
   }
 })
 screens[2]=()=>{
   const d={...state}
   segment('语音识别',['本地识别','远程接口'],d,'asr',update)
   const key=password('远程识别密钥')
   toggle('唤醒词「你好，奶龙」',d,'wake')
   const wake=detail.lastChild
   function update(){key.parentNode.hidden=!d.asr;wake.hidden=!!d.asr||current.config.dialect!=='deepseek'}
   update()
   if(current.voiceprintBound!=null){
     const bind=btn(voiceprintLabel(),()=>voiceprint('open'),'row')
     bind.id='voiceprint'
     detail.append(bind)
   }
   segment('控制目标',['Windows','安卓 ADB'],d,'target')
   toggle('虚拟光标',d,'cursor')
   saveButton(()=>{
     const data={asr_mode:d.asr?'http':'local',asr_api_key:key.value,wake_word:+d.wake+'',device_target:d.target?'android':'windows',virtual_cursor:+d.cursor+''}
     key.value='';return data
   })
 }
 screens[3]=()=>{
   const d={...state}
   range('截图长边',d,'edge',640,3840,' px')
   range('JPEG 质量',d,'quality',30,95,'%')
   saveButton(()=>({capture_max_edge:String(d.edge),capture_jpeg_quality:String(d.quality)}))
 }
 screens[4]=()=>{
   if(current.preview){
     skills.forEach(s=>toggle(s.name,s,'enabled'))
     detail.append(el('small','','仅模拟开关，不安装或调用技能。'));return
   }
   detail.append(row(btn('示例',()=>post('directory','examples')),btn('技能目录',()=>post('directory')),btn('刷新',()=>post('skills'))))
   if(current.installing)detail.append(el('p','mint','正在安装 · '+current.installing))
   for(const s of current.skills){
     const b=btn('',()=>post('skill',s.id),'row')
     const label=el('span','',s.name);label.append(el('small','',s.desc))
     b.append(svg('grid'),label,el('small',s.enabled?'mint':'',s.enabled?'停用':'启用'));detail.append(b)
   }
   for(const error of current.errors)detail.append(el('p','warn',error))
 }
 screens[5]=()=>{
   detail.append(btn('对话历史',()=>post('history'),'row'),btn('管理待恢复任务',()=>nav(1),'row'))
   detail.append(el('p','','未完成任务最多保留 7 天，恢复执行前需要确认。'))
   if(!current.busy)detail.append(btn('清空本次对话列表',()=>confirmAction('清空本次对话列表','不会删除后台记忆和待恢复任务。',()=>post('clear')),'row warn'))
 }
 screens[6]=()=>{
   if(!current.preview){
     picker('桌面角色',pets,state.pet,i=>post('pet',skins[i]))
     picker('键盘配列',['65%','98 键','108 键','MacBook'],state.keyboard,i=>post('keyboard',keyboard[i]))
   }else detail.append(el('small','','预览模式不启动桌宠进程。'))
   segment('主题色',['极光青','冰川蓝','星云紫'],state,'tint',()=>{applyStyle();post('style',{tint:state.tint,opacity:state.opacity})})
   range('面板不透明度',state,'opacity',48,100,'%',applyStyle)
   $('#detail input[type=range]').onchange=()=>post('style',{tint:state.tint,opacity:state.opacity})
   toggle('流体动效',state,'motion',()=>post('motion',state.motion))
   detail.append(btn('切换到经典菜单',()=>post('classic'),'row'))
 }
 function applyStyle(){
   document.documentElement.style.setProperty('--mint',['#96ffe5','#9cdcff','#d5b8ff'][state.tint])
   $('#orb').style.filter='hue-rotate('+[0,40,105][state.tint]+'deg)'
   panel.style.setProperty('--glass',state.opacity+'%')
 }
 function updateControls(){
   if(current.preview)return
   detail.append(el('p','mint',current.update||''))
   detail.append(btn(current.checking?'检查或下载中…':'检查更新',()=>post('check'),'row'))
   if(current.newVersion&&!current.checking)detail.append(btn(current.downloaded?(current.installable?'安装并重启':'打开下载目录'):'下载更新 '+current.newVersion,()=>post('update'),'row primary'))
 }
 screens[7]=()=>{
   toggle('完成提示音',state,'sound',()=>setConfig({sound:state.sound}))
   if(!current.preview){
     toggle('定时检查更新',state,'update',()=>setConfig({auto_update_check:+state.update+''}))
     updateControls()
     detail.append(btn('打开网页控制台',()=>post('console'),'row'))
     if(current.restart)detail.append(btn('以管理员身份重启',()=>post('restart'),'row'))
   }
   detail.append(btn(current.preview?'退出预览':'退出 MiniSkydive',()=>confirmAction('确认退出','将关闭本次客户端。',()=>post('exit')),'row warn'))
 }
 screens[8]=()=>{
   detail.append(el('h2','','MiniSkydive'),el('p','',current.preview?'Windows 离线预览':current.version||'本地开发版'))
   if(!current.preview)detail.append(btn('GitHub 项目主页',()=>post('repository'),'row'))
   updateControls()
 }
 function update(v,route){
   const old=current
   current=v
   const c=v.config
   Object.assign(state,{asr:+(c.asr_mode==='http'),wake:c.wake_word==='1',target:+(c.device_target==='android'),cursor:c.virtual_cursor==='1',
      edge:Number(c.capture_max_edge),quality:Number(c.capture_jpeg_quality),sound:v.sound,update:c.auto_update_check==='1',
      motion:v.motion,pet:skins.indexOf(v.appearance),keyboard:keyboard.indexOf(v.keyboard),opacity:v.opacity,tint:v.tint})
   applyStyle()
   panel.classList.toggle('still',!v.motion)
   originalChoose(Math.max(0,modesById.indexOf(v.mode)))
   conversation()
   render()
   if(route){
     if(pop.open)pop.close()
     originalShow(Math.max(0,tabs.indexOf(route[0])))
     if(route[0]==='历史')post('history')
     if(route[0]==='设置'&&pages.includes(route[1]))openPage(pages.indexOf(route[1]))
   }else if(activeTab()===2&&[1,4,5,6,7,8].includes(page)){
     originalOpen(page)
     $('#heading small').textContent=v.preview?'仅本次预览有效':''
   }
   if(pop.open&&pop.dataset.usage&&JSON.stringify(old?.usage)!==JSON.stringify(v.usage))usage()
   if($('#voiceprint'))$('#voiceprint').textContent=voiceprintLabel()
   if(v.enrollment && (!old?.enrollment || (pop.open && JSON.stringify(old.enrollment)!==JSON.stringify(v.enrollment)))){
     enrollment(v.enrollment)
   }else if(!v.enrollment && pop.dataset.enrolling && pop.open)pop.close()
   if(activeTab()===2&&page>=0&&$('#heading small'))$('#heading small').textContent=v.preview?'仅本次预览有效':v.saving?'正在保存…':''
   if(v.tip&&old&&v.tip!==old.tip)notify(v.tip)
   if(first){
     first=false
     panel.classList.add('ready')
     bridge.postMessage('painted')
     if(activeTab()===0)message.focus()
   }
 }
 bridge.addEventListener('message',({data})=>{
   if(data.fold)return post('fold',message.value)
   if(data.park){
     if(pop.open)pop.close()
     $('#detail').replaceChildren()
     pop.replaceChildren()
     files=[]
     reading=false
     showFiles()
     extra.value=pending=''
     first=true
     return
   }
   if(first&&data.state)message.value=data.draft||''
   if(data.files||typeof data.reading==='boolean'){
     if(data.files)files=data.files
     if(typeof data.reading==='boolean')reading=data.reading
     showFiles()
   }
   if(data.state)update(data.state,data.route)
   if(data.history)history(data.history)
   if(data.message)notify(data.message)
   if(data.submitted&&message.value===pending)message.value=''
   if(data.amended)extra.value=''
 })
})()
