/* 瓷研社 · 移动端 App 化增强（v9）
   1) 底部 5 栏 Tab：首页 / 分类 / 站点 / 竞品 / 收藏，状态与页面视图自动同步
   2) 下拉刷新：页面在顶部时下拉触发 refresh(true)，带旋转指示器
   3) 与 Android / iOS 壳配合：触控反馈、抽屉手势关闭 */
(function(){
  var nav=document.getElementById('tabbar');
  if(!nav) return;
  var tabs=[
    {id:'home',label:'首页',ic:'<path d="M3 10.8 12 3.2l9 7.6"/><path d="M5.6 9.4V20h4.9v-5.2h3V20h4.9V9.4"/>'},
    {id:'cats',label:'分类',ic:'<rect x="3.6" y="3.6" width="7" height="7" rx="1.8"/><rect x="13.4" y="3.6" width="7" height="7" rx="1.8"/><rect x="3.6" y="13.4" width="7" height="7" rx="1.8"/><rect x="13.4" y="13.4" width="7" height="7" rx="1.8"/>'},
    {id:'sites',label:'站点',ic:'<circle cx="12" cy="12" r="8.6"/><path d="M3.4 12h17.2M12 3.4c2.6 2.4 3.9 5.3 3.9 8.6s-1.3 6.2-3.9 8.6c-2.6-2.4-3.9-5.3-3.9-8.6S9.4 5.8 12 3.4Z"/>'},
    {id:'compare',label:'竞品',ic:'<path d="M4 19.5V10M10 19.5V4.5M16 19.5v-6.5M21 19.5H3"/>'},
    {id:'saved',label:'收藏',ic:'<path d="M5.5 4.2Q5.5 2.6 7.2 2.6h9.6q1.7 0 1.7 1.6V21.4L12 16.6 5.5 21.4Z"/>'}
  ];
  nav.innerHTML=tabs.map(function(t){
    var badge=t.id==='saved'?'<i class="tbBadge" hidden></i>':'';
    return '<button type="button" data-tab="'+t.id+'" aria-label="'+t.label+'" onclick="window.__tabGo(\''+t.id+'\')">'
      +'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+t.ic+'</svg>'
      +'<span>'+t.label+'</span>'+badge+'</button>';
  }).join('');

  function syncTabs(){
    var menuOn=document.body.classList.contains('menuOn');
    var cur=menuOn?'cats':(view==='sites'?'sites':view==='compare'?'compare':(view==='feed'&&cat===SAVED)?'saved':'home');
    var btns=nav.querySelectorAll('button');
    for(var i=0;i<btns.length;i++){
      var on=btns[i].getAttribute('data-tab')===cur;
      btns[i].classList.toggle('on',on);
      if(on)btns[i].setAttribute('aria-current','page');else btns[i].removeAttribute('aria-current');
    }
    var badge=nav.querySelector('.tbBadge');
    if(badge){var n=(typeof saved!=='undefined'&&saved&&saved.size)||0;badge.hidden=!n;badge.textContent=n>99?'99+':String(n);}
  }
  window.__syncTabs=syncTabs;
  window.__tabGo=function(id){
    if(id==='home'){closeMenu&&closeMenu();choose(0);}
    else if(id==='cats'){toggleMenu();return syncTabs();}
    else if(id==='sites'){closeMenu&&closeMenu();sitesPage();}
    else if(id==='compare'){closeMenu&&closeMenu();comparePage();}
    else if(id==='saved'){closeMenu&&closeMenu();choose(SAVED);}
    syncTabs();
  };

  // 包装全局导航函数，让 Tab 高亮跟随页面切换（含顶部 Logo、搜索、推荐位等入口）
  ['choose','sitesPage','comparePage','openMenu','closeMenu','home'].forEach(function(fn){
    var orig=window[fn];
    if(typeof orig!=='function') return;
    window[fn]=function(){var r=orig.apply(this,arguments);try{syncTabs();}catch(e){}return r;};
  });
  document.addEventListener('click',function(){setTimeout(syncTabs,0);},true);
  document.addEventListener('keydown',function(e){if(e.key==='Escape')setTimeout(syncTabs,0);});
  syncTabs();

  // ---------- 下拉刷新 ----------
  var ptr=document.createElement('div');
  ptr.id='ptr';ptr.setAttribute('aria-hidden','true');ptr.innerHTML='<i></i>';
  document.body.appendChild(ptr);
  var startY=0,pulling=false,dist=0,busyPtr=false,TH=62;
  function resetPtr(){dist=0;ptr.classList.remove('ready');ptr.style.opacity='0';ptr.style.transform='translate(-50%,-44px)';ptr.style.setProperty('--deg','0deg');}
  window.addEventListener('touchstart',function(e){
    if(busyPtr||document.body.classList.contains('menuOn')||e.touches.length!==1)return;
    if(window.scrollY<=0&&!/^(INPUT|TEXTAREA|SELECT)$/.test((e.target&&e.target.tagName)||'')){startY=e.touches[0].clientY;pulling=true;dist=0;}
  },{passive:true});
  window.addEventListener('touchmove',function(e){
    if(!pulling)return;
    var dy=e.touches[0].clientY-startY;
    if(dy<=0||window.scrollY>0){pulling=false;resetPtr();return;}
    dist=Math.min(104,dy*0.5);
    ptr.style.transform='translate(-50%,'+(dist-44)+'px)';
    ptr.style.opacity=String(Math.min(1,dist/36));
    ptr.style.setProperty('--deg',Math.round(dist*4.5)+'deg');
    ptr.classList.toggle('ready',dist>=TH);
    if(e.cancelable&&dist>6)e.preventDefault();
  },{passive:false});
  window.addEventListener('touchend',function(){
    if(!pulling)return;pulling=false;
    if(dist>=TH){
      busyPtr=true;ptr.classList.add('spin','ready');ptr.style.opacity='1';ptr.style.transform='translate(-50%,10px)';
      var done=function(){setTimeout(function(){busyPtr=false;ptr.classList.remove('spin','ready');resetPtr();},450);};
      try{var p=refresh(true);if(p&&p.then)p.then(done,done);else done();}catch(e){done();}
    }else resetPtr();
  },{passive:true});
  window.addEventListener('touchcancel',function(){pulling=false;if(!busyPtr)resetPtr();},{passive:true});
})();
