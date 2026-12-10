(() => {
  'use strict';
  const form=document.querySelector('#issue-follow-form'),body=form?.querySelector('textarea[name=body]');
  const editor=document.querySelector('#rich-reply-editor'),field=form?.elements.namedItem('body_html');
  const tools=document.querySelector('#rich-reply-tools'),panel=document.querySelector('#rich-reply-panel'),toggle=document.querySelector('#rich-reply-toggle'),error=document.querySelector('#rich-reply-error');
  if(!body||body.disabled||!editor||!field)return;
  if(tools)tools.hidden=true;
  let active=false;
  const tags=new Set('p div br b strong i em u s strike span ul ol li table thead tbody tfoot tr td th blockquote h1 h2 h3 h4 sub sup img'.split(' '));
  const drop=new Set('script style iframe object embed svg math template head title noscript textarea select button audio video'.split(' '));
  const palette={"white":"#ffffff","black":"#111827","gray":"#d1d5db","dark":"#4b5563","blue":"#dbeafe","navy":"#1e3a8a","green":"#dcfce7","yellow":"#fef3c7","red":"#fee2e2","pink":"#fce7f3","purple":"#ede9fe","orange":"#ffedd5"};
  const rules=new Set([...Object.keys(palette).flatMap(k=>['rr-bg-'+k,'rr-fg-'+k]),...['left','center','right','justify'].map(k=>'rr-align-'+k),'rr-bold','rr-italic','rr-under']);
  const tplImgRe=/^\/plantillas\/imagen\/([1-9]\d{0,9})$/;
  const issueImgRe=/^\/incidencias\/([1-9]\d{0,8})\/archivos\/([1-9]\d{0,9})\?ver=1$/;
  function color(raw){
    raw=String(raw||'').trim().toLowerCase();
    const names={white:'#ffffff',black:'#000000',gray:'#808080',grey:'#808080',red:'#ff0000',blue:'#0000ff',green:'#008000',yellow:'#ffff00'};
    raw=names[raw]||raw;
    if(/^#[0-9a-f]{3}$/.test(raw))raw='#'+[...raw.slice(1)].map(x=>x+x).join('');
    let rgb=/^#[0-9a-f]{6}$/.test(raw)?[1,3,5].map(i=>parseInt(raw.slice(i,i+2),16)):null;
    if(!rgb){const m=raw.match(/^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$/);if(m)rgb=m.slice(1).map(Number);}
    if(!rgb||rgb.some(x=>x>255))return null;
    const distance=v=>[1,3,5].reduce((n,i,j)=>n+(rgb[j]-parseInt(v.slice(i,i+2),16))**2,0);
    return Object.keys(palette).sort((a,b)=>distance(palette[a])-distance(palette[b]))[0];
  }
  function safeFragment(html){
    // Template content is inert: no pasted script, link, image, style or remote URL is activated.
    const template=document.createElement('template');template.innerHTML=html;
    const fragment=document.createDocumentFragment();let count=0;
    function copy(src,dest,depth){
      if(++count>3000||depth>48)return;
      if(src.nodeType===3){dest.append(document.createTextNode(src.data));return;}
      if(src.nodeType!==1)return;
      const tag=src.localName.toLowerCase();
      if(drop.has(tag))return;
      if(tag==='img'){
        const rawSrc=(src.getAttribute('src')||'').trim();
        let rel=rawSrc;
        try{const u=new URL(rawSrc,location.origin);if(u.origin===location.origin)rel=u.pathname+u.search;}catch{}
        const mTpl=rel.match(tplImgRe),mIss=rel.match(issueImgRe);
        if(!mTpl&&!mIss)return;
        const img=document.createElement('img');
        img.src=rel;
        if(mTpl)img.dataset.tplImg=mTpl[1];
        if(mIss)img.dataset.inlineFid=mIss[2];
        img.alt=(src.getAttribute('alt')||'Firma').slice(0,120);
        img.className='rr-inline-img';
        dest.append(img);
        return;
      }
      let target=dest;
      if(tags.has(tag)){
        target=document.createElement(tag);dest.append(target);
        const classes=new Set([...src.classList].filter(x=>rules.has(x)));
        const css=src.style;
        for(const [prop,pre] of [['backgroundColor','rr-bg-'],['color','rr-fg-']]){const tone=color(css[prop]);if(tone)classes.add(pre+tone);}
        const align=css.textAlign||src.getAttribute('align');
        if(['left','center','right','justify'].includes(align))classes.add('rr-align-'+align);
        if(/^(bold|bolder|[6-9]00)$/.test(css.fontWeight))classes.add('rr-bold');
        if(css.fontStyle==='italic')classes.add('rr-italic');
        if(css.textDecoration.includes('underline'))classes.add('rr-under');
        if(classes.size)target.className=[...classes].join(' ');
        if(tag==='td'||tag==='th')for(const attr of ['colspan','rowspan']){const v=src.getAttribute(attr);if(/^\d{1,2}$/.test(v||'')&&+v>=1&&+v<=50)target.setAttribute(attr,String(+v));}
      }
      for(const child of src.childNodes)copy(child,target,depth+1);
    }
    for(const child of template.content.childNodes)copy(child,fragment,0);
    return fragment;
  }
  function plainText(root){
    const blocks=new Set('p div blockquote h1 h2 h3 h4 ul ol li table thead tbody tfoot tr'.split(' '));
    let text='';
    function walk(node){
      if(node.nodeType===3){text+=node.data;return;}
      const tag=node.localName;
      if(tag==='br'||blocks.has(tag))text+='\n';
      for(const child of node.childNodes)walk(child);
      if(tag==='th'||tag==='td')text+='\t';
      else if(blocks.has(tag))text+='\n';
    }
    walk(root);
    return text.split('\n').map(line=>line.trim()).join('\n').replace(/\n{3,}/g,'\n\n').trim();
  }
  function sync(){
    if(!active)return true;
    const temp=document.createElement('div');temp.append(safeFragment(editor.innerHTML));
    const html=temp.innerHTML,text=plainText(temp),hasImg=!!temp.querySelector('img[src]');
    if(text.length>4000||new TextEncoder().encode(html).length>24000){
      error.textContent='La respuesta admite hasta 4,000 caracteres y 24 KB de formato.';
      body.setCustomValidity(error.textContent);return false;
    }
    error.textContent='';body.setCustomValidity('');body.value=text;field.value=(text||hasImg)?html:'';
    body.dispatchEvent(new Event('input',{bubbles:true}));return true;
  }
  function open(shouldFocus=true){
    if(active)return;
    active=true;panel.hidden=false;body.classList.add('rich-reply-source');
    if(toggle)toggle.textContent='Usar texto sin formato';
    editor.replaceChildren();
    if(field.value)editor.append(safeFragment(field.value));
    else if(body.value)editor.append(document.createTextNode(body.value));
    if(shouldFocus)editor.focus();
    sync();
  }
  function plain(){
    if(!sync())return;
    active=false;field.value='';panel.hidden=true;body.classList.remove('rich-reply-source');
    if(toggle)toggle.textContent='Editar con formato';
    body.focus();
  }
  if(toggle)toggle.addEventListener('click',()=>active?plain():open());
  function paste(event){
    const clip=event.clipboardData,html=clip?.getData('text/html');
    if(!html&&!active)return;
    event.preventDefault();
    const fragment=html?safeFragment(html):document.createTextNode(clip?.getData('text/plain')||'');
    if(!active){
      const before=body.value.slice(0,body.selectionStart),after=body.value.slice(body.selectionEnd);
      open();editor.replaceChildren(document.createTextNode(before),fragment,document.createTextNode(after));editor.focus();
    }else{
      const selection=getSelection();
      if(selection?.rangeCount&&editor.contains(selection.anchorNode)&&editor.contains(selection.focusNode)){
        const last=fragment.nodeType===11?fragment.lastChild:fragment;
        if(!last)return;
        const range=selection.getRangeAt(0);range.deleteContents();range.insertNode(fragment);range.setStartAfter(last);range.collapse(true);selection.removeAllRanges();selection.addRange(range);
      }else editor.append(fragment);
    }
    sync();
  }
  body.addEventListener('paste',paste);editor.addEventListener('paste',paste);
  editor.addEventListener('input',sync);
  editor.addEventListener('drop',e=>e.preventDefault());
  form.querySelectorAll('[data-rich-command]').forEach(button=>{
    button.addEventListener('mousedown',e=>e.preventDefault());
    button.addEventListener('click',()=>{editor.focus();document.execCommand(button.dataset.richCommand,false,null);sync();});
  });
  form.addEventListener('submit',e=>{if(active&&!sync()){e.preventDefault();e.stopImmediatePropagation();editor.focus();}},true);
  body.addEventListener('invalid',e=>{if(active){e.preventDefault();editor.focus();if(!error.textContent)error.textContent='Escribe una respuesta válida.';}});
  const tplDataEl=document.querySelector('#reply-templates-data');
  const tplMap=tplDataEl?JSON.parse(tplDataEl.textContent):{};
  form.addEventListener('change',e=>{
    const select=e.target;
    if(!active||!select?.matches?.('[data-template]')||!select.value)return;
    e.stopImmediatePropagation();
    const opt=select.selectedOptions?.[0];
    const tplName=opt?.dataset?.tplName||'';
    const entry=tplMap[tplName];
    const frag=entry?.html?safeFragment(entry.html):document.createTextNode(select.value);
    const curText=plainText(editor),hasImg=!!editor.querySelector('img[src]');
    if(!curText&&!hasImg){
      editor.replaceChildren(frag);
    }else{
      editor.append(document.createElement('br'),frag);
    }
    select.selectedIndex=0;
    const menu=select.closest('details.issue-template-menu');
    if(menu)menu.open=false;
    sync();
    editor.focus();
  },true);
  open(false);
})();
