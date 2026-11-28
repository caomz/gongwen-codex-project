#!/usr/bin/env python3
"""Create a DSH index file; does not publish, contact a host, or verify remote commits."""
import argparse
from datetime import datetime
from pathlib import Path
import re
from urllib.parse import urlsplit
from cluster import ROOT, new_json, output_json, read_json


def build_index(repository, commit, published_at, author):
    url=urlsplit(repository)
    if url.scheme!='https' or not url.netloc or url.username or url.password or url.fragment or url.query or not url.path.strip('/'):
        raise ValueError('repository必须为无凭据的HTTPS仓库URL')
    if not re.fullmatch(r'[a-f0-9]{40}',commit) or len(set(commit))==1:
        raise ValueError('commit必须为实际40位SHA；不接受占位值')
    date=datetime.fromisoformat(published_at.replace('Z','+00:00'))
    if date.tzinfo is None:raise ValueError('发布时间必须带时区')
    if not isinstance(author,str) or not author.strip():raise ValueError('必须提供实际发布者名称')
    package=read_json(ROOT/'package.json')
    return {'format':1,'title':{'en':'Gongwen Skills Cluster','zh':'公文专业 Skills 集群'},
      'plugins':[{'name':package['name'],'title':{'en':'Gongwen Skills Cluster','zh':'公文专业 Skills 集群'},
      'description':{'en':'Specialist official-document skills. Alpha; read capability and acceptance boundaries.','zh':'分工起草、审校、排版与验收；Alpha预览，请阅读能力和人工验收边界。'},
      'author':author,'homepage':repository,'repository':{'url':repository},
      'versions':[{'version':package['version'],'publishTimestamp':int(date.timestamp()),
                  'source':{'type':'git','url':repository,'commit':commit},'engines':{'dsh':package['engines']['dsh']}}]}]}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repository',required=True);p.add_argument('--commit',required=True)
    p.add_argument('--published-at',required=True);p.add_argument('--author',required=True)
    p.add_argument('-o','--output',required=True)
    args=p.parse_args(argv)
    try:
        new_json(args.output,build_index(args.repository,args.commit,args.published_at,args.author))
        output_json({'ok':True,'file_created':True,'published':False,'remote_commit_verified':False,
                     'requires':['DSH目标版本实机验收','确认远端commit可访问','HTTPS静态托管索引','发现页安装验收']})
        return 0
    except (ValueError,OSError,KeyError):
        output_json({'ok':False,'message':'索引未创建；检查必填参数、实际commit、时区及输出路径。'});return 2

if __name__=='__main__':raise SystemExit(main())
