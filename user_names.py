"""Conservative display-name normalization for existing and new accounts."""
import re
import time

PARTICLES=frozenset(("de","del","la","las","los","y","e","da","das","do","dos","van","von"))
ROMAN=frozenset(("II","III","IV","VI","VII","VIII","IX","XI","XII","XIII"))

def normalize(value):
    clean=" ".join(value.split())
    if not clean:
        return value
    # Preserve intentionally mixed-case spellings, accents and punctuation.
    if not (clean.isupper() or clean.islower()):
        return clean
    words=clean.split()
    formatted=[]
    for index,word in enumerate(words):
        if index and word.casefold() in PARTICLES:
            formatted.append(word.lower())
        elif index==len(words)-1 and word.upper() in ROMAN:
            formatted.append(word.upper())
        else:
            formatted.append(word.title())
    result=" ".join(formatted)
    # Avoid changes beyond case and whitespace (e.g. Unicode expansions).
    return result if len(result)<=200 and result.casefold()==clean.casefold() else clean

def normalize_existing(db):
    import security_core as security
    rows=db.rows("SELECT id,name FROM users WHERE password<>'disabled' ORDER BY id")
    changed=0
    now=int(time.time())
    for row in rows:
        old=row["name"]
        new=normalize(old)
        if new!=old and db.run("UPDATE users SET name=? WHERE id=? AND name=?",new,row["id"],old).rowcount:
            # System migration, not a user-initiated action. Never log names or credentials.
            security.audit(db,{},now,"normalizacion_nombre: usuario #"+str(row["id"]),"correcto")
            changed+=1
    return {"revisados":len(rows),"corregidos":changed}
