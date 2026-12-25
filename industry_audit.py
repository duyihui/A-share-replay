"""Read-only comparison of membership labels against the same file's industry paths."""
from collections import defaultdict
from functools import lru_cache
import pandas as pd


@lru_cache(maxsize=2)
def audit(key):
    for encoding in ("utf-8-sig","gbk"):
        try:
            df=pd.read_csv(key[0],dtype=str,encoding=encoding,keep_default_na=False)
            break
        except UnicodeDecodeError:
            if encoding=="gbk":
                raise
    df.columns=df.columns.str.strip()
    required={"classification_name","stock_code","industry"}
    if not required.issubset(df.columns):
        raise ValueError("缺少行业路径或代码列")
    paths=defaultdict(set)
    rows=[]
    for row in df.to_dict("records"):
        code=row["stock_code"].strip().split(".")[0].zfill(6)
        name=row["classification_name"].strip()
        if not code.isdigit() or len(code)!=6 or not name:
            continue
        path=tuple(p.strip() for p in row["industry"].split("-") if p.strip())
        if path:
            paths[code].add(path)
        rows.append((code,row.get("stock_name",""),name,path))
    mapping=defaultdict(list)
    conflicts=[]
    unknown=[]
    missing=0
    for code,stock,name,path in rows:
        if not path:
            missing+=1
        if len(paths[code])!=1:
            unknown.append([code,stock,name])
            continue
        path=next(iter(paths[code]))
        if name not in path:
            conflicts.append([code,stock,name," / ".join(path)])
        elif name not in mapping[code]:
            mapping[code].append(name)
    fallback=[]
    for code,options in paths.items():
        if code not in mapping and len(options)==1:
            leaf=next(iter(options))[-1]
            mapping[code].append(leaf)
            fallback.append([code,leaf])
    return dict(mapping),dict(rows=len(rows),covered=len(mapping),missing=missing,
                              conflicts=conflicts,unknown=unknown,fallback=fallback)
