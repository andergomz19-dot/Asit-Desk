"""Exercise Chato permissions, safe input, contextual guides and AI fallback."""
import os,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import chato,help_center

class Notice(Exception):
    def __init__(self,message,status=400):
        super().__init__(message)
        self.status=status

def reject(form,flags,status=400):
    try: chato.validate(form,flags,Notice)
    except Notice as err: assert err.status==status,(err,err.status)
    else: raise AssertionError("Unsafe input was accepted")

def main():
    flags={"help":True,"tickets":True,"tasks":True,"help_ai":True,"respond":True}
    assert "reportes" not in {m["id"] for m in chato.modules(flags)}
    assert chato.current_module("/incidencias/123","panel",flags)=="incidencias"
    assert chato.current_module("/reportes","panel",flags)=="inicio"
    assert chato.current_module("/","tareas",flags)=="tareas"
    base=dict(question="¿Cómo asigno una incidencia?",module="incidencias",intent="guide",history=[])
    q=chato.validate(base,flags,Notice)
    for data in (dict(base,question="Contraseña: secreta"),dict(base,question="Consulta INC-12345"),dict(base,history=["correo test@example.test"]),dict(base,ticket_id=123),dict(base,history=["uno","dos","tres"]),dict(base,intent="write")):
        reject(data,flags)
    reject(dict(base,module="reportes"),flags,403)
    reject(dict(base,intent="draft"),{"help":True,"tickets":True},403)
    with patch.dict(os.environ,{"ASIT_CHATO_ENABLED":"1","OPENAI_API_KEY":""}):
        assert chato.enabled()
        assert not chato.context("/incidencias/123","panel",flags)["ai"]
        with patch.object(help_center,"provider",side_effect=AssertionError("Provider should not be called")):
            result=chato.reply(q,flags,False)
            assert result["mode"]=="manual" and result["sources"]
            assert result["links"]==[dict(id="incidencias",label="Incidencias",url="/incidencias")]
            for mode in ("draft","plan"):
                response=chato.reply(dict(q,intent=mode),flags,False)
                assert response["mode"]=="manual"
                assert ("Borrador" if mode=="draft" else "Plan de trabajo") in response["answer"]
        with patch.object(help_center,"provider",return_value="Respuesta de prueba") as provider:
            result=chato.reply(q,flags,True)
            assert result["mode"]=="ia" and result["answer"]=="Respuesta de prueba"
            assert provider.call_args.kwargs["chato_context"]==dict(module="incidencias",intent="guide",history=[])
        with patch.object(help_center,"provider",return_value=None):
            assert chato.reply(q,flags,True)["mode"]=="manual"
    with patch.dict(os.environ,{"ASIT_CHATO_ENABLED":"0"}):
        assert not chato.enabled()
    print("Chato: permisos, datos sensibles, contexto, borradores y respaldo local verificados.",flush=True)
if __name__=="__main__":main()
