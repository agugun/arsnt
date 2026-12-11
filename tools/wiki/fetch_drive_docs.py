#!/usr/bin/env python3
"""Authenticated, read-only export of the five ARSNT Google Docs into a private staging directory.
Use a local OAuth desktop client. No tokens or private document IDs are written to the public Wiki.
"""
import argparse
import json
import tempfile
from pathlib import Path
from build_drive_wiki import GUIDES, sha, nodes

SCOPES=['https://www.googleapis.com/auth/drive.readonly','https://www.googleapis.com/auth/documents.readonly']
MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
FIELDS='id,name,mimeType,version,modifiedTime,parents,trashed'

def check_review(drive,docs,id):
    token=None
    while True:
        r=drive.comments().list(fileId=id,fields='nextPageToken,comments(id,resolved,deleted)',pageSize=100,pageToken=token).execute()
        if any(not c.get('resolved') and not c.get('deleted') for c in r.get('comments',[])):
            raise ValueError('Unresolved comment in a guide; resolve review before export')
        token=r.get('nextPageToken')
        if not token: break
    doc=docs.documents().get(documentId=id,includeTabsContent=True,suggestionsViewMode='SUGGESTIONS_INLINE').execute()
    if any(k.startswith('suggested') and v for n in nodes(doc) for k,v in n.items()):
        raise ValueError('Unaccepted suggestion in a guide; resolve review before export')
    return doc.get('revisionId')

def fetch(drive,docs,folder_id,out):
    if out.exists(): raise ValueError('Choose a new private export folder')
    files=[]; token=None
    while True:
        r=drive.files().list(q=f"'{folder_id}' in parents and trashed = false and mimeType = 'application/vnd.google-apps.document'",fields='nextPageToken,files('+FIELDS+')',pageSize=100,pageToken=token).execute()
        files+=r.get('files',[]); token=r.get('nextPageToken')
        if not token: break
    selected={}
    for name in GUIDES:
        matches=[f for f in files if f['name']=='ARSNT — '+name]
        if len(matches)!=1: raise ValueError(f'Expected exactly one Google Doc for {name}, found {len(matches)}')
        selected[name]=matches[0]['id']
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.arsnt-export-',dir=out.parent) as tmp:
        stage=Path(tmp)/'exports'; stage.mkdir(mode=0o700); inventory={}
        before={n:(drive.files().get(fileId=i,fields=FIELDS).execute(),check_review(drive,docs,i)) for n,i in selected.items()}
        for n,i in selected.items():
            data=drive.files().export(fileId=i,mimeType=MIME).execute(); path=stage/('ARSNT — '+n+'.docx'); path.write_bytes(data);path.chmod(0o600)
            inventory[n]={'sha256':sha(path),'modifiedTime':before[n][0].get('modifiedTime'),'drive_version':before[n][0].get('version')}
        for n,i in selected.items():
            after=drive.files().get(fileId=i,fields=FIELDS).execute(); rev=check_review(drive,docs,i)
            if after!=before[n][0] or rev!=before[n][1]: raise ValueError(f'{n} changed during export; retry after review')
        (stage/'export-review.json').write_text(json.dumps(inventory,indent=2)+'\n'); stage.rename(out)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--folder-id',required=True);p.add_argument('--client-secrets',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    try:
        if not __import__('re').fullmatch(r'[A-Za-z0-9_-]+',a.folder_id): raise ValueError('Expected a Drive folder ID')
        cred=InstalledAppFlow.from_client_secrets_file(str(a.client_secrets),SCOPES).run_local_server(port=0,access_type='online')
        fetch(build('drive','v3',credentials=cred,cache_discovery=False),build('docs','v1',credentials=cred,cache_discovery=False),a.folder_id,a.out.resolve())
    except Exception as e: p.exit(1,f'Export failed: {e}\n')
if __name__=='__main__': main()
