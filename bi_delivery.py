"""Executive delivery from a single ACL-filtered BI snapshot, not a prediction model."""
import io
import math
import re
import unicodedata
import zipfile
from collections import Counter
from datetime import datetime
from html import escape
from statistics import median
from urllib.parse import urlencode
import bi
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table as PDFTable, TableStyle, PageBreak
from reportlab.graphics.shapes import Drawing, Rect, String, Circle, Line
from reportlab.lib.units import mm

NAVY="142A47";BLUE="2563EB";TEAL="087F8C";LIGHT="EDF3F8";MUTED="52677C";RED="B42318"
TERMINAL=("Resuelta","Cerrada")
MAX_TICKETS=20000
MAX_AREAS=20
FILTER_NAMES={"date_from":"Desde","date_to":"Hasta","date_basis":"Fecha base","cliente":"Cliente oficial al cierre",
    "area":"Área","responsable":"Responsable / resolutor","prioridad":"Prioridad","estado":"Estado","sla":"Semáforo SLA",
    "cliente_operativo":"Cliente operativo","clasificacion":"Clasificación","solucion":"Solución","canal":"Canal",
    "tipo":"Tipo de solicitud","resolutor":"Resolutor","antiguedad":"Antigüedad","proyecto":"Proyecto","asignado":"Responsable actual",
    "drill_date":"Día seleccionado","drill_type":"Tipo de día"}
BASIS={"created":"Creación","resolved":"Resolución / cierre registrado","updated":"Última actualización"}
METHODS=[
    "Población: incidencias autorizadas con los filtros y la fecha base seleccionados. Estado actual, no histórico al corte.",
    "Cumplimiento del plazo de cierre: resueltas/cerradas evaluables cumplidas dividido entre cierres evaluables; no incluye casos sin SLA.",
    "Tiempo promedio de resolución, mediana y P90: horas calendario entre primer evento registrado y resolución registrada; P90 por rango más próximo.",
    "Antigüedad activa: horas calendario desde creación hasta generación. Asignación: fecha de área SLA registrada; no primera respuesta.",
    "Variaciones: periodo previo de igual duración con los mismos filtros y atribución actual; no se interpretan como una fotografía histórica.",
    "Reaperturas: transiciones registradas de un estado terminal a uno activo. No se estiman datos faltantes.",
    "Cliente operativo: oficial al cierre si existe; en otro caso cliente identificado actualmente. Área: atribución del cierre o área actual.",
    "La tendencia utiliza fechas propias de creación y resolución y puede incluir casos fuera de la cohorte de indicadores.",
    "Alertas por reglas operativas (vencido, crítico, sin asignar, 7 días o más), no pronósticos ni inferencias causales.",
    "Los expedientes eliminados no forman parte de la población. El detalle de folios está en Excel; el PDF muestra una lista priorizada de hasta 12."
]

def slug(value):
    value=unicodedata.normalize("NFKD",value).encode("ascii","ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+","-",value).strip("-")[:55] or "area"

def fmt(v,unit=""):
    return "Sin datos" if v is None else f"{v:,.2f}".rstrip("0").rstrip(".")+unit if isinstance(v,float) else f"{v:,}"+unit

def compact(value,n=120):
    return str(value) if len(str(value))<=n else str(value)[:n-1]+"…"

def percent(n,d):
    return round(n*100/d,1) if d else None

def groups(tickets,key):
    return sorted(Counter(r.get(key) or "Sin registro" for r in tickets).items(),key=lambda p:(-p[1],p[0].casefold()))

def analytics(data):
    rows=data["tickets"];active=[r for r in rows if r["state"] not in TERMINAL]
    closed=[r for r in rows if r["state"] in TERMINAL]
    assessed=[r for r in closed if r["tone"] in ("green","red")]
    passed=sum(r["tone"]=="green" for r in assessed)
    times=sorted(r["mttr"] for r in closed if r["mttr"] is not None)
    overdue=[r for r in active if r["tone"]=="red"]
    critical=[r for r in active if r["priority"]=="Crítica"]
    unassigned=[r for r in active if r["assigned"]=="Sin asignar"]
    aged=[r for r in active if r["age_hours"] is not None and r["age_hours"]>=168]
    alerts=[]
    for r in active:
        flags=[]
        if r["tone"]=="red":flags.append("Plazo vencido")
        if r["priority"]=="Crítica":flags.append("Crítica")
        if r["assigned"]=="Sin asignar":flags.append("Sin asignar")
        if r["age_hours"] is not None and r["age_hours"]>=168:flags.append("7 días o más")
        if flags:
            alerts.append(dict(r,flags=", ".join(flags),score=4*("Plazo vencido" in flags)+3*("Crítica" in flags)+2*("Sin asignar" in flags)+("7 días o más" in flags)))
    alerts.sort(key=lambda r:(-r["score"],-(r["age_hours"] or 0),r["id"]))
    classifications=groups(rows,"classification")
    top=next(((k,n) for k,n in classifications if k!="Sin clasificación"),None)
    total=len(rows)
    insights=[
        f"{len(active)} de {total} incidencias están activas ({fmt(percent(len(active),total),'%')}); {len(closed)} están resueltas o cerradas.",
        f"{passed} de {len(assessed)} cierres evaluables cumplieron el SLA ({fmt(percent(passed,len(assessed)),'%')})." if assessed else "No hay cierres con SLA evaluable; no se puede calcular cumplimiento.",
        f"{len(overdue)} activas vencidas, {len(critical)} críticas y {len(unassigned)} sin asignar. Las categorías pueden coincidir.",
        f"Clasificación registrada más frecuente: {compact(top[0],100)} ({top[1]} incidencias)." if top else "No hay clasificación registrada en la población."
    ]
    actions=[]
    if overdue:actions.append(("P1","Revisar incidencias vencidas",len(overdue),"Supervisor de área","Validar causa y plan de atención"))
    if critical:actions.append(("P1","Priorizar incidencias críticas activas",len(critical),"Supervisor de área","Confirmar responsable y escalamiento"))
    if unassigned:actions.append(("P1","Asignar incidencias pendientes",len(unassigned),"Coordinación de área","Distribuir según capacidad"))
    if aged:actions.append(("P2","Revisar antigüedad de 7 días o más",len(aged),"Responsable del caso","Confirmar bloqueo y próxima acción"))
    quality=data["explorer"]["quality"]
    if quality["without_classification"]:actions.append(("P2","Completar clasificación",quality["without_classification"],"Responsable del caso","Validar catálogo aplicable"))
    if quality["without_client"]:actions.append(("P2","Verificar cliente operativo",quality["without_client"],"Supervisor de área","Validar atribución"))
    if not actions:actions=[("P3","Mantener seguimiento periódico",0,"Supervisor de área","Sin alertas bajo las reglas aplicadas")]
    return dict(total=total,active=len(active),closed=len(closed),overdue=len(overdue),critical=len(critical),unassigned=len(unassigned),
        aged=len(aged),assessed=len(assessed),passed=passed,sla=percent(passed,len(assessed)),mttr=round(sum(times)/len(times),2) if times else None,
        median=round(median(times),2) if times else None,p90=times[math.ceil(.9*len(times))-1] if times else None,time_sample=len(times),
        alerts=alerts,insights=insights,actions=actions,quality=quality,states=groups(rows,"state"),
        classifications=classifications,clients=groups(rows,"operational_client"),channels=groups(rows,"channel"))

def metadata(data,area,now):
    f=data["filters"]
    return dict(area=area,period=f["date_from"]+" a "+f["date_to"],basis=BASIS[f["date_basis"]],
        generated=datetime.fromtimestamp(now,bi.TZ).strftime("%d/%m/%Y %H:%M CDMX"))

def filter_lines(data):
    f=data["filters"]
    names={k:dict(data["options"][v]) for k,v in (("cliente","clientes"),("responsable","responsables"))}
    for key,label in FILTER_NAMES.items():
        val=f.get(key)
        if not val:continue
        if isinstance(val,list):val=", ".join(names.get(key,{}).get(x,x) for x in val)
        if key=="date_basis":val=BASIS[val]
        yield label,str(val)

def literal(cell,value):
    cell.value=value
    if isinstance(value,str):cell.data_type="s"

def table_sheet(ws,headers,rows,widths,table_name):
    ws.append(list(headers))
    for row in rows:
        ws.append(list(row))
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value,str):cell.data_type="s"
            cell.alignment=Alignment(vertical="top",wrap_text=True)
    for i,w in enumerate(widths,1):ws.column_dimensions[get_column_letter(i)].width=w
    if ws.max_row>1:
        table=Table(displayName=table_name,ref=ws.dimensions)
        table.tableStyleInfo=TableStyleInfo(name="TableStyleMedium2",showRowStripes=True,showColumnStripes=False)
        ws.add_table(table)
    ws.freeze_panes="A2"

def executive_excel(data,area,now):
    a=analytics(data);meta=metadata(data,area,now);wb=bi.workbook(data,as_object=True)
    ws=wb.create_sheet("Informe_Ejecutivo",0)
    ws.sheet_view.showGridLines=False
    for i in range(1,13):ws.column_dimensions[get_column_letter(i)].width=13
    def merged(r,c1,c2,text,fill=None,color=NAVY,size=11,bold=False):
        ws.merge_cells(start_row=r,start_column=c1,end_row=r,end_column=c2)
        cell=ws.cell(r,c1);literal(cell,text)
        cell.font=Font(name="Calibri",size=size,bold=bold,color=color)
        cell.alignment=Alignment(vertical="center",wrap_text=True)
        if fill:
            for col in range(c1,c2+1):ws.cell(r,col).fill=PatternFill("solid",fgColor=fill)
    merged(1,1,12,"ASIT DESK  |  INFORME EJECUTIVO BI",NAVY,"FFFFFF",21,True);ws.row_dimensions[1].height=38
    merged(2,1,12,compact(area,180),LIGHT,NAVY,15,True);ws.row_dimensions[2].height=32
    merged(3,1,12,meta["period"]+"  |  "+meta["basis"]+"  |  "+meta["generated"],None,MUTED,10);ws.row_dimensions[3].height=25
    merged(4,1,12,"Uso interno · Población filtrada y autorizada · Estado actual al generar",None,MUTED,10)
    cards=[("Incidencias",a["total"]),("Activas",a["active"]),("Resueltas / cerradas",a["closed"]),("Cumplimiento del plazo",fmt(a["sla"],"%")),
           ("Incidencias vencidas",a["overdue"]),("Críticas activas",a["critical"]),("Sin asignar",a["unassigned"]),("Tiempo promedio de resolución",fmt(a["mttr"]," h"))]
    for i,(label,value) in enumerate(cards):
        row=6+(i//4)*3;col=1+(i%4)*3
        merged(row,col,col+2,label,LIGHT,MUTED,10,True);ws.row_dimensions[row].height=22
        merged(row+1,col,col+2,value,LIGHT,RED if i in (4,5,6) and value else NAVY,22,True);ws.row_dimensions[row+1].height=34
    merged(12,1,12,"HALLAZGOS Y DECISIONES",NAVY,"FFFFFF",12,True);ws.row_dimensions[12].height=24
    for i,line in enumerate(a["insights"],13):
        merged(i,1,12,line,None,NAVY,11);ws.row_dimensions[i].height=30
    merged(17,1,12,"Mediana: "+fmt(a["median"]," h")+"  |  P90: "+fmt(a["p90"]," h")+"  |  n tiempos: "+str(a["time_sample"])+"  |  n cierres SLA: "+str(a["assessed"]),LIGHT,NAVY,11,True);ws.row_dimensions[17].height=26
    merged(19,1,12,"ANÁLISIS VISUAL",NAVY,"FFFFFF",12,True);ws.row_dimensions[19].height=24
    distributions=wb.create_sheet("Distribuciones")
    table_sheet(distributions,("Dimensión","Grupo","Incidencias","Participación %"),
        [(label,name,n,percent(n,a["total"])) for label,key in (("Estado","states"),("Cliente operativo","clients"),("Clasificación","classifications"),("Canal","channels")) for name,n in a[key]],(24,46,18,20),"DistribucionesBI")
    if a["states"]:
        chart=BarChart();chart.type="bar";chart.title="Incidencias por estado";chart.x_axis.title="Incidencias";chart.legend=None
        chart.add_data(Reference(distributions,min_col=3,min_row=1,max_row=1+len(a["states"])),titles_from_data=True)
        chart.set_categories(Reference(distributions,min_col=2,min_row=2,max_row=1+len(a["states"])));chart.width=14;chart.height=9.5
        ws.add_chart(chart,"A21")
    trend=wb["Tendencia_Diaria"]
    chart=LineChart();chart.title="Entradas y resoluciones";chart.y_axis.title="Incidencias"
    chart.add_data(Reference(trend,min_col=2,max_col=3,min_row=1,max_row=trend.max_row),titles_from_data=True)
    chart.set_categories(Reference(trend,min_col=1,min_row=2,max_row=trend.max_row));chart.width=14;chart.height=9.5
    ws.add_chart(chart,"G21")
    merged(42,1,12,"Consulta Plan_de_Accion, Alertas_Prioritarias y Detalle_Tickets para dar seguimiento. Tendencias por fecha propia.",None,MUTED,10)
    ws.row_dimensions[42].height=28
    ws.freeze_panes="A5";ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation="landscape";ws.page_setup.paperSize=ws.PAPERSIZE_A4;ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=1
    ws.print_area="A1:L42"
    actions=wb.create_sheet("Plan_de_Accion",1)
    table_sheet(actions,("Prioridad","Acción sugerida","Casos","Rol sugerido","Siguiente paso"),a["actions"],(14,43,12,26,46),"AccionesBI")
    alerts=wb.create_sheet("Alertas_Prioritarias",2)
    table_sheet(alerts,("Folio","Asunto","Cliente operativo","Área","Responsable","Prioridad","Estado","SLA","Antigüedad (h)","Alertas"),
        [(r["folio"],r["title"],r["operational_client"],r["area"],r["assigned"],r["priority"],r["state"],r["sla"],r["age_hours"],r["flags"]) for r in a["alerts"]],
        (22,52,30,27,30,15,18,25,18,40),"AlertasBI")
    if alerts.max_row>1:alerts.conditional_formatting.add("I2:I"+str(alerts.max_row),ColorScaleRule(start_type="min",start_color="E7F5ED",end_type="max",end_color="FECACA"))
    method=wb.create_sheet("Metodologia")
    table_sheet(method,("Concepto","Descripción"),[("Alcance",area),("Periodo",meta["period"]),("Fecha base",meta["basis"]),("Generado",meta["generated"]),
        *filter_lines(data),*(("Definición",m) for m in METHODS)],(29,112),"MetodologiaBI")
    for row in method.iter_rows(min_row=2):
        method.row_dimensions[row[0].row].height=min(150,max(30,15*(1+len(str(row[1].value))//95)))
    for sheet in wb:
        sheet.sheet_view.showGridLines=False
        sheet.sheet_properties.pageSetUpPr.fitToPage=True
        if sheet!=ws:
            sheet.page_setup.orientation="landscape";sheet.page_setup.fitToWidth=1;sheet.page_setup.fitToHeight=0;sheet.print_title_rows="1:1"
    detail=wb["Detalle_Tickets"];detail.column_dimensions["B"].width=52
    for row in detail.iter_rows(min_row=2):
        row[1].alignment=Alignment(wrap_text=True,vertical="top")
        detail.row_dimensions[row[0].row].height=min(110,max(20,15*(1+len(str(row[1].value or ""))//65)))
    wb.active=0
    out=io.BytesIO();wb.save(out);return out.getvalue()

def _detail_pdf(data,area,now):
    a=analytics(data);meta=metadata(data,area,now)
    out=io.BytesIO()
    doc=SimpleDocTemplate(out,pagesize=A4,rightMargin=36,leftMargin=36,topMargin=45,bottomMargin=40,
        title="ASIT DESK - Informe ejecutivo BI",author="ASIT DESK")
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name="BIHero",fontName="Helvetica-Bold",fontSize=21,leading=25,textColor=colors.HexColor("#"+NAVY),spaceAfter=8))
    styles.add(ParagraphStyle(name="BISection",fontName="Helvetica-Bold",fontSize=13,leading=17,textColor=colors.HexColor("#"+NAVY),spaceBefore=9,spaceAfter=5))
    styles.add(ParagraphStyle(name="BIText",fontName="Helvetica",fontSize=9.5,leading=13,textColor=colors.HexColor("#"+NAVY),spaceAfter=4,wordWrap="CJK"))
    styles.add(ParagraphStyle(name="BISmall",fontName="Helvetica",fontSize=8,leading=11,textColor=colors.HexColor("#"+MUTED),wordWrap="CJK"))
    styles.add(ParagraphStyle(name="BIHeader",fontName="Helvetica-Bold",fontSize=9,leading=11,textColor=colors.white,wordWrap="CJK"))
    styles.add(ParagraphStyle(name="BIValue",fontName="Helvetica-Bold",fontSize=19,leading=22,textColor=colors.HexColor("#"+NAVY)))
    def p(value,style="BIText"):return Paragraph(escape(str(value)).replace("\n","<br/>"),styles[style])
    width=doc.width
    def grid(headers,rows,widths):
        t=PDFTable([[p(x,"BIHeader") for x in headers]]+[[p(x,"BISmall") for x in row] for row in rows],colWidths=widths,repeatRows=1,hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#"+NAVY)),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#"+LIGHT)]),("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
        return t
    def bars(title,values):
        # Render safe labels in a table; use vector bars, no external image or font.
        limit=5;vals=values[:limit]
        if len(values)>limit:vals=vals+[("Otros",sum(n for _,n in values[limit:]))]
        maxv=max((n for _,n in vals),default=1) or 1
        result=[]
        for label,n in vals:
            draw=Drawing(150,13);draw.add(Rect(0,3,145,7,fillColor=colors.HexColor("#"+LIGHT),strokeColor=None))
            draw.add(Rect(0,3,145*n/maxv,7,fillColor=colors.HexColor("#"+TEAL),strokeColor=None))
            result.append([p(compact(label,60),"BISmall"),draw,p(str(n),"BISmall")])
        if not result:result=[[p("Sin registros","BISmall"),p(""),p("0","BISmall")]]
        t=PDFTable(result,colWidths=[width-205,165,40],hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"MIDDLE"),("BOTTOMPADDING",(0,0),(-1,-1),2),("TOPPADDING",(0,0),(-1,-1),2)]))
        return [p(title,"BISection"),t]
    def page(canvas,doc):
        canvas.setFillColor(colors.HexColor("#"+NAVY));canvas.rect(0,A4[1]-25,A4[0],25,fill=1,stroke=0)
        canvas.setFillColor(colors.white);canvas.setFont("Helvetica-Bold",9);canvas.drawString(36,A4[1]-16,"ASIT DESK  /  REPORTES BI")
        canvas.setFillColor(colors.HexColor("#"+MUTED));canvas.setFont("Helvetica",8);canvas.drawString(36,23,"Uso interno | "+meta["generated"]);canvas.drawRightString(A4[0]-36,23,"Página "+str(doc.page))
    story=[p("Informe ejecutivo de desempeño","BIHero"),p(compact(area,180),"BISection"),p(meta["period"]+" | Fecha base: "+meta["basis"],"BIText"),
        p("Población autorizada y filtrada · Estado actual al generar","BISmall")]
    cards=[("Incidencias",a["total"]),("Activas",a["active"]),("Resueltas / cerradas",a["closed"]),("Cumplimiento del plazo",fmt(a["sla"],"%")),
           ("Vencidas activas",a["overdue"]),("Críticas activas",a["critical"]),("Sin asignar",a["unassigned"]),("Tiempo promedio de resolución",fmt(a["mttr"]," h"))]
    k=PDFTable([[[p(label,"BISmall"),p(value,"BIValue")] for label,value in cards[i:i+4]] for i in (0,4)],colWidths=[width/4]*4)
    k.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#"+LIGHT)),("BOX",(0,0),(-1,-1),.5,colors.white),("INNERGRID",(0,0),(-1,-1),2,colors.white),("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),9),("BOTTOMPADDING",(0,0),(-1,-1),9)]))
    story+=[Spacer(1,8),k,p("Hallazgos del periodo","BISection")]+[p("• "+s) for s in a["insights"]]
    story+=[p("Mediana "+fmt(a["median"]," h")+" | P90 "+fmt(a["p90"]," h")+" | n tiempos "+str(a["time_sample"])+" | n cierres SLA "+str(a["assessed"]),"BISmall")]
    story+=bars("Distribución de incidencias por estado",a["states"])
    story+=bars("Principales clasificaciones",a["classifications"])
    story+=[PageBreak(),p("Prioridades y plan de acción","BIHero"),p("Acciones sugeridas por reglas operativas; los responsables deben validar las causas.","BISmall"),
        grid(["Prioridad","Acción sugerida","Casos","Rol sugerido"],[(x[0],x[1],x[2],x[3]) for x in a["actions"]],[55,width-207,45,107]),
        p("Folios que requieren atención","BISection"),
        p(f"{len(a['alerts'])} folios con alertas. Se muestran hasta 12; el Excel conserva la lista completa.","BISmall")]
    story+=[grid(["Folio","Responsable","Alertas"],[(compact(r["folio"],38),compact(r["assigned"],60),r["flags"]) for r in a["alerts"][:12]],[115,135,width-250])] if a["alerts"] else [p("Sin alertas bajo las reglas aplicadas.")]
    story+=[p("Calidad de la información","BISection"),p(f"{a['quality']['without_client']} sin cliente identificado · {a['quality']['without_classification']} sin clasificación · {a['quality']['without_sla']} sin SLA evaluable · {a['quality']['without_resolution_date']} cierres sin fecha registrada.","BIText"),
        PageBreak(),p("Alcance, comparación y metodología","BIHero")]
    story+=[grid(["Indicador","Valor","Variación vs. anterior"],[(x["label"],fmt(x["value"]),fmt(x["delta"])) for x in data["kpis"]],[width-180,85,95]),
        p("Filtros aplicados","BISection"),grid(["Filtro","Selección"],[(k,compact(v,240)) for k,v in filter_lines(data)],[130,width-130]),
        p("Definiciones y límites","BISection")]+[p("• "+s,"BISmall") for s in METHODS]
    doc.build(story,onFirstPage=page,onLaterPages=page)
    return out.getvalue()

def executive_pdf(data,area,now):
    """Vector executive dashboard followed by the existing audit and action report."""
    a=analytics(data);meta=metadata(data,area,now)
    out=io.BytesIO()
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from pathlib import Path
    from reportlab.lib.utils import simpleSplit
    from pypdf import PdfReader, PdfWriter
    W,H=landscape(A4)
    c=canvas.Canvas(out,pagesize=(W,H))
    c.setTitle("ASIT DESK | Command Center BI")
    def ink(hex):return colors.HexColor(hex)
    def box(x,y,w,h,fill="#102842",stroke="#294b68",r=8):
        c.setFillColor(ink(fill));c.setStrokeColor(ink(stroke));c.roundRect(x,y,w,h,r,fill=1,stroke=1)
    def label(x,y,text,size=9,color="#d8ebff",bold=False,center=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica",size);c.setFillColor(ink(color))
        (c.drawCentredString if center else c.drawString)(x,y,str(text))
    def fit(x,y,text,width,size=9,color="#d8ebff",bold=False,center=False):
        font="Helvetica-Bold" if bold else "Helvetica"
        while size>6 and c.stringWidth(str(text),font,size)>width:size-=.5
        label(x,y,text,size,color,bold,center)
    c.setFillColor(ink("#07182b"));c.rect(0,0,W,H,fill=1,stroke=0)
    margin=24;usable=W-48
    box(margin,H-67,usable,47,"#123651","#365f7d")
    label(37,H-39,"ASIT DESK  /  COMMAND CENTER BI",18,"#ffffff",True)
    label(37,H-54,"INTELIGENCIA OPERATIVA  |  INFORME EJECUTIVO",8,"#9fd9f6",True)
    c.setFont("Helvetica",8);c.setFillColor(ink("#c4d9ec"));c.drawRightString(W-37,H-39,meta["generated"])
    c.drawRightString(W-37,H-54,meta["period"])
    fit(26,H-82,area+" | Fecha base: "+meta["basis"],usable,9)
    cards=[("INCIDENCIAS",a["total"],"#38bdf8"),("ACTIVAS",a["active"],"#fbbf24"),("FINALIZADAS",a["closed"],"#34d399"),("VENCIDAS",a["overdue"],"#fb7185"),("SLA CIERRE",fmt(a["sla"],"%"),"#2dd4bf"),("Tiempo promedio de resolución",fmt(a["mttr"]," h"),"#a78bfa")]
    cw=(usable-5*6)/6
    for i,(name,v,col) in enumerate(cards):
        x=margin+i*(cw+6);box(x,H-143,cw,50);c.setFillColor(ink(col));c.rect(x+5,H-98,cw-10,2,fill=1,stroke=0)
        label(x+9,H-112,name,7,"#b3cde2",True);fit(x+9,H-133,fmt(v) if isinstance(v,(int,float)) else v,cw-18,20,col,True)
    pw=(usable-8)/2;py=H-282;ph=130
    box(margin,py,pw,ph);box(margin+pw+8,py,pw,ph)
    label(margin+10,py+ph-15,"INCIDENCIAS POR CLIENTE",10,"#edf7ff",True)
    label(margin+pw+18,py+ph-15,"PRODUCTIVIDAD | TOP 7 AGENTES",10,"#edf7ff",True)
    logos={"PEMEX":"pemex","CNBV":"cnbv","Nacional Financiera":"nafin","Bancomext":"bancomext","Banrural":"banrural","Banco del Bienestar":"bienestar","Jubilados de Luz y Fuerza":"lyf"}
    palette=["#38bdf8","#2dd4bf","#a78bfa","#fbbf24","#f472b6","#818cf8","#34d399"]
    clients=a["clients"][:7];step=(pw-14)/max(1,len(clients))
    for i,(name,n) in enumerate(clients):
        x=margin+7+step*(i+.5);logo=logos.get(name)
        if logo:
            try:c.drawImage(ImageReader(str(Path(__file__).resolve().parent/"static"/("cliente-"+logo+".webp"))),x-20,py+54,40,39,preserveAspectRatio=True,anchor="c",mask="auto")
            except (OSError,ValueError):pass
        fit(x,py+42,compact(name,25),step-3,7,"#b7d1e7",center=True)
        label(x,py+24,fmt(n),14,palette[i],True,True)
        label(x,py+12,fmt(percent(n,a["total"]),"%"),7,"#b7d1e7",center=True)
    agents=[r for r in data["ranking"] if r["resolved"]>0][:7];step=(pw-14)/max(1,len(agents));maximum=max((r["resolved"] for r in agents),default=1)
    for i,r in enumerate(agents):
        x=margin+pw+15+step*(i+.5);height=56*r["resolved"]/maximum
        c.setFillColor(ink(palette[i]));c.roundRect(x-9,py+29,18,height,4,fill=1,stroke=0)
        label(x,py+33+height,fmt(r["resolved"]),9,"#ffffff",True,True)
        fit(x,py+14,compact(r["name"],22),step-2,7,"#b7d1e7",center=True)
    if not clients:label(margin+12,py+55,"Sin datos",10)
    if not agents:label(margin+pw+20,py+55,"Sin resoluciones atribuidas",10)
    by_area=data.get("executive",{}).get("areas",[])
    if not by_area:
        by_area=[]
        for name,n in groups(data["tickets"],"area"):
            rr=[r for r in data["tickets"] if r["area"]==name];closed=[r for r in rr if r["state"] in TERMINAL and r["tone"] in ("green","red")]
            by_area.append(dict(area=name,total=n,late=sum(r["state"] not in TERMINAL and r["tone"]=="red" for r in rr),sla=percent(sum(r["tone"]=="green" for r in closed),len(closed))))
    by_area=sorted(by_area,key=lambda x:-x["total"]);shown=by_area[:7]
    y=H-437;box(margin,y,usable,147,"#081f39","#28516e")
    label(margin+10,y+131,"DESEMPEÑO POR DEPARTAMENTO",10,"#e9f7ff",True)
    fit(margin+usable-220,y+131,"Tamaño relativo · volumen de incidencias",210,8,"#a5c5e2")
    step=(usable-20)/max(1,len(shown));maxarea=max((r["total"] for r in shown),default=1)
    for i,r in enumerate(shown):
        x=margin+10+step*(i+.5);rad=min(step*.45,52,32+20*math.sqrt(r["total"]/maxarea));cy=y+65
        col=palette[i%len(palette)];c.setFillColor(ink("#113452"));c.setStrokeColor(ink(col));c.setLineWidth(1.2);c.circle(x,cy,rad,fill=1,stroke=1);c.setLineWidth(.45);c.circle(x,cy,rad+3,fill=0,stroke=1)
        lines=simpleSplit(r["area"],"Helvetica-Bold",7,rad*1.6)[:2]
        for j,line in enumerate(lines):label(x,cy+13-j*8,line,7,"#eef7ff",True,True)
        label(x,cy-9,fmt(r["total"]),15,col,True,True)
        label(x,cy-20,"SLA "+fmt(r["sla"],"%"),7,"#ffffff",False,True)
        label(x,cy-30,str(r["late"])+" vencidas",6,"#fda4af",False,True)
    if len(by_area)>len(shown):label(margin+10,y+7,"Se muestran 7 áreas de "+str(len(by_area))+"; consulte el detalle.",7)
    sy=H-490;box(margin,sy,usable,45)
    label(margin+10,sy+30,"ESTADOS DE INCIDENCIAS",8,"#c7def0",True)
    stcolors={"Nueva":"#38bdf8","En atención":"#818cf8","En espera":"#fbbf24","Escalada":"#fb7185","Resuelta":"#34d399","Cerrada":"#94a3b8"}
    x=margin+10;barw=usable-20
    for state,n in a["states"]:
        w=barw*n/max(1,a["total"]);c.setFillColor(ink(stcolors.get(state,"#64748b")));c.rect(x,sy+20,w,5,fill=1,stroke=0);x+=w
    for i,(state,n) in enumerate(a["states"]):fit(margin+10+i*(barw/max(1,len(a["states"]))),sy+7,state+" "+str(n),barw/max(1,len(a["states"]))-2,7)
    iy=H-546;box(margin,iy,usable,48)
    risk=max(by_area,key=lambda r:r["late"],default=None)
    best=max((r for r in by_area if r["sla"] is not None),key=lambda r:r["sla"],default=None)
    insights=[("Mayor demanda",clients[0][0] if clients else "Sin datos"),("Mayor productividad",agents[0]["name"] if agents else "Sin datos"),("Mejor cumplimiento del plazo",best["area"]+" · "+fmt(best["sla"],"%") if best else "Sin datos"),("Atención prioritaria",risk["area"]+" · "+str(risk["late"])+" vencidas" if risk and risk["late"] else "Sin vencidas")]
    for i,(k,v) in enumerate(insights):
        x=margin+10+i*usable/4;label(x,iy+31,k.upper(),7,"#9ac5e5",True);fit(x,iy+15,v,usable/4-18,9,"#fda4af" if i==3 else "#e8f7ff",True)
    label(margin,20,"Uso interno · Datos autorizados · Estado actual al generar · Consulte las páginas siguientes para metodología y acciones.",7,"#9bb6cf")
    c.showPage();c.save()
    writer=PdfWriter()
    for source in (out.getvalue(),_detail_pdf(data,area,now)):
        for pg in PdfReader(io.BytesIO(source)).pages:writer.add_page(pg)
    result=io.BytesIO();writer.write(result);return result.getvalue()


def deliver(db,uid,admin,env,now,notice,kind):
    if kind not in ("ejecutivo","pdf","areas"):raise notice("Formato de entrega no válido.")
    f,_,_=bi.filters(env,now,notice)
    # Ready-to-deliver reports use the filtered cohort rather than one matrix cell.
    # The existing raw export remains available for the selected drill-down.
    f.update(pivot_a="",pivot_b="",pivot_selected="")
    snapshot=bi.records(db,uid,admin,now)
    def query(filters):
        return dict(env,QUERY_STRING=urlencode(filters,doseq=True))
    base=bi.dataset(db,uid,admin,query(f),now,notice,record_cache=snapshot)
    if len(base["tickets"])>MAX_TICKETS:raise notice("Reduce el periodo o los filtros: máximo 20,000 incidencias por entrega.")
    f=base["filters"]
    areas=sorted({r["area"] for r in base["tickets"]},key=str.casefold)
    scope=f["area"][0] if len(f["area"])==1 else "Consulta consolidada"
    stem="ASIT_BI_"+slug(scope)+"_"+f["date_from"]+"_"+f["date_to"]
    if kind=="ejecutivo":return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",stem+".xlsx",executive_excel(base,scope,now)
    if kind=="pdf":return "application/pdf",stem+".pdf",executive_pdf(base,scope,now)
    if not areas:raise notice("No hay incidencias por área en el periodo seleccionado.")
    if len(areas)>MAX_AREAS:raise notice("Selecciona hasta 20 áreas con incidencias por paquete.")
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for n,area in enumerate(areas,1):
            data=bi.dataset(db,uid,admin,query(dict(f,area=[area])),now,notice,record_cache=snapshot)
            prefix=f"{n:02d}_{slug(area)}/ASIT_BI_{slug(area)}_{f['date_from']}_{f['date_to']}"
            z.writestr(prefix+".xlsx",executive_excel(data,area,now))
            z.writestr(prefix+".pdf",executive_pdf(data,area,now))
    return "application/zip","ASIT_BI_Areas_"+f["date_from"]+"_"+f["date_to"]+".zip",output.getvalue()
