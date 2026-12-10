"""Safe, bounded rich reply fragments. No active content, URLs or remote assets."""
from html import escape
from html.parser import HTMLParser
import re

TAGS=set("p div br b strong i em u s strike span ul ol li table thead tbody tfoot tr td th blockquote h1 h2 h3 h4 sub sup img".split())
DROP=set("script style iframe object embed svg math template head title noscript textarea select button audio video".split())
BLOCK=set("p div ul ol li tr table blockquote h1 h2 h3 h4".split())
_RE_TPL_IMG=re.compile(r"^/plantillas/imagen/([1-9][0-9]{0,9})$")
_RE_ISSUE_IMG=re.compile(r"^/incidencias/([1-9][0-9]{0,8})/archivos/([1-9][0-9]{0,9})\?ver=1$")
PALETTE={"white":"#ffffff","black":"#111827","gray":"#d1d5db","dark":"#4b5563","blue":"#dbeafe","navy":"#1e3a8a","green":"#dcfce7","yellow":"#fef3c7","red":"#fee2e2","pink":"#fce7f3","purple":"#ede9fe","orange":"#ffedd5"}
RULES={**{"rr-bg-"+k:"background-color:"+v for k,v in PALETTE.items()},**{"rr-fg-"+k:"color:"+v for k,v in PALETTE.items()},
       **{"rr-align-"+v:"text-align:"+v for v in ("left","center","right","justify")},
       "rr-bold":"font-weight:bold","rr-italic":"font-style:italic","rr-under":"text-decoration:underline"}
DEFAULT={"table":"border-collapse:collapse;width:100%;margin:8px 0;table-layout:auto",
         "td":"border:1px solid #9ca3af;padding:6px 8px;vertical-align:top",
         "th":"border:1px solid #9ca3af;padding:6px 8px;vertical-align:top;background-color:#e5e7eb;font-weight:bold"}
def color_token(raw):
    raw=raw.strip().lower()
    named={"white":"#ffffff","black":"#000000","gray":"#808080","grey":"#808080","red":"#ff0000","blue":"#0000ff","green":"#008000","yellow":"#ffff00"}
    raw=named.get(raw,raw)
    if re.fullmatch(r"#[0-9a-f]{3}",raw):raw="#"+''.join(ch*2 for ch in raw[1:])
    if re.fullmatch(r"#[0-9a-f]{6}",raw):
        rgb=tuple(int(raw[i:i+2],16) for i in (1,3,5))
    else:
        m=re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)",raw)
        if not m:return None
        rgb=tuple(map(int,m.groups()))
        if max(rgb)>255:return None
    return min(PALETTE,key=lambda k:sum((a-int(PALETTE[k][i:i+2],16))**2 for a,i in zip(rgb,(1,3,5))))

class Fragment(HTMLParser):
    def __init__(self,mail=False):
        super().__init__(convert_charrefs=True)
        self.out=[];self.text=[];self.stack=[];self.dropped=[];self.count=0;self.mail=mail;self.has_image=False
    def handle_starttag(self,tag,attrs):
        tag=tag.lower()
        if self.dropped:
            if tag in DROP:self.dropped.append(tag)
            return
        if tag in DROP:self.dropped.append(tag);return
        if tag not in TAGS:return
        self.count+=1
        if self.count>1500 or len(self.stack)>48:raise ValueError("El formato contiene demasiados elementos.")
        attrs=dict(attrs)
        if tag=="img":
            src=(attrs.get("src") or "").strip()
            m_tpl=_RE_TPL_IMG.fullmatch(src)
            m_issue=_RE_ISSUE_IMG.fullmatch(src)
            if not (m_tpl or m_issue):return
            self.has_image=True
            alt=escape(" ".join((attrs.get("alt") or "Firma").split())[:120],quote=True)
            if self.mail and m_issue:
                self.out.append(f'<img src="cid:asit-inline-{m_issue.group(2)}@amhi.mx" alt="{alt}" style="display:block;max-width:520px;height:auto;border:0;margin:8px 0">')
            elif m_tpl:
                tid=m_tpl.group(1)
                self.out.append(f'<img src="{escape(src,quote=True)}" data-tpl-img="{tid}" alt="{alt}" class="rr-inline-img">')
            elif m_issue:
                fid=m_issue.group(2)
                self.out.append(f'<img src="{escape(src,quote=True)}" data-inline-fid="{fid}" alt="{alt}" class="rr-inline-img">')
            return
        tokens=set(x for x in (attrs.get("class") or "").split() if x in RULES)
        for item in (attrs.get("style") or "").split(";"):
            key,sep,val=item.partition(":");key=key.strip().lower();val=val.strip().lower()
            if not sep:continue
            if key in ("background-color","color"):
                tone=color_token(val)
                if tone:tokens.add(("rr-bg-" if key=="background-color" else "rr-fg-")+tone)
            elif key=="text-align" and val in ("left","center","right","justify"):tokens.add("rr-align-"+val)
            elif key=="font-weight" and val in ("bold","bolder","600","700","800","900"):tokens.add("rr-bold")
            elif key=="font-style" and val=="italic":tokens.add("rr-italic")
            elif key=="text-decoration" and val=="underline":tokens.add("rr-under")
        alignment=(attrs.get("align") or "").lower()
        if alignment in ("left","center","right","justify"):tokens.add("rr-align-"+alignment)
        # Only small integer table spans, never arbitrary attributes.
        out=[]
        if tag in ("td","th"):
            for key in ("rowspan","colspan"):
                val=attrs.get(key) or ""
                if re.fullmatch(r"\d{1,2}",val) and 1<=int(val)<=50:out.append(f' {key}="{int(val)}"')
        if self.mail:
            styles=[DEFAULT[tag]] if tag in DEFAULT else []
            styles.extend(RULES[x] for x in sorted(tokens))
            if styles:out.append(' style="'+escape(";".join(styles),quote=True)+'"')
        elif tokens:out.append(' class="'+ " ".join(sorted(tokens))+'"')
        self.out.append("<"+tag+"".join(out)+">")
        if tag=="br":self.text.append("\n")
        else:
            if tag in BLOCK:self.text.append("\n")
            self.stack.append(tag)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag!="br":self.handle_endtag(tag)
    def handle_endtag(self,tag):
        if self.dropped:
            if tag==self.dropped[-1]:self.dropped.pop()
            return
        if tag not in self.stack:return
        while self.stack:
            current=self.stack.pop();self.out.append("</"+current+">")
            if current in ("td","th"):self.text.append("\t")
            elif current in BLOCK:self.text.append("\n")
            if current==tag:break
    def handle_data(self,data):
        if not self.dropped:
            self.out.append(escape(data));self.text.append(data)
    def finish(self):
        self.close()
        # An unterminated dropped element must not prevent closing the allowed stack.
        self.dropped.clear()
        while self.stack:self.handle_endtag(self.stack[-1])
        text="\n".join(line.strip(" \t\r") for line in "".join(self.text).splitlines()).strip()
        text=re.sub(r"\n{3,}","\n\n",text)
        return "".join(self.out),text

def sanitize(raw):
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>24000:raise ValueError("El formato supera 24 KB.")
    parser=Fragment();parser.feed(raw);html,text=parser.finish()
    if len(text)>4000 or len(html.encode("utf-8"))>24000:raise ValueError("La respuesta admite hasta 4,000 caracteres y 24 KB de formato.")
    return (html if (text or parser.has_image) else ""),text

def prepare(form,notice):
    raw=form.get("body_html","")
    if not raw:return form
    try:html,text=sanitize(raw)
    except ValueError as exc:raise notice(str(exc))
    return dict(form,body_html=html,body=text)

def mail_html(text):
    return escape(text).replace("\n","<br>")

def render_mail(prefix,fragment,suffix):
    parser=Fragment(mail=True);parser.feed(fragment);html,_=parser.finish()
    return '<div>'+mail_html(prefix)+'</div><div>'+html+'</div><div>'+mail_html(suffix)+'</div>'
