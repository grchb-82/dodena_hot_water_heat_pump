"""Legacy CSV import, ignoring the File integration header and invalid rows."""
import csv
from .model import numeric, parse_time

def import_csv(path):
    rows=[]; skipped=0
    try:
        with open(path,encoding='utf-8-sig',newline='') as f:
            for fields in csv.reader(f,delimiter=';'):
                if len(fields)!=9: continue
                try:
                    time,water,power,room,mode,runtime,request,device,usable=fields
                    parse_time(time)
                    water=numeric(water.replace(',','.'))
                    if water is None or not 5<=water<=75: raise ValueError('temperature')
                    rows.append(dict(time=time,water=water,power=numeric(power),room=numeric(room),mode=mode,runtime=numeric(runtime),request=numeric(request),device=device,usable=usable.strip()=='1'))
                except (ValueError,TypeError): skipped+=1
    except FileNotFoundError: pass
    return rows,skipped

def merge(rows,new):
    keys={(parse_time(r['time']),r['water']) for r in rows}
    count=0
    for r in new:
        k=(parse_time(r['time']),r['water'])
        if k not in keys: rows.append(r); keys.add(k); count+=1
    return count
