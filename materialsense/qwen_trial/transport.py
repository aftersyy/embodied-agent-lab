"""Only the official Beijing endpoint, streaming Responses, ephemeral dialog."""
import json
import re
import random
import time
import httpx
from kimi_trial.isolation import Failure

URL='https://dashscope.aliyuncs.com/compatible-mode/v1/responses'
ENGINE=('qwen4-max','xhigh','bailian')

def provide(secret):
    def send(body):
        if not (body['model']==ENGINE[0] and body['reasoning']=={'effort':ENGINE[1]} and body['store'] is False and body['parallel_tool_calls'] is False and set(body)=={'model','input','tools','reasoning','store','parallel_tool_calls','stream'}):
            raise Failure("model settings changed")
        for attempt in range(4):
            emitted=False
            try:
                with httpx.Client(follow_redirects=False,timeout=httpx.Timeout(310,connect=18)) as cli:
                    with cli.stream("POST",URL,headers={"Authorization":"Bearer "+secret,"Accept":"text/event-stream"},json=body) as resp:
                        if resp.status_code!=200:
                            err=resp.read().decode(errors='ignore').lower()
                            hints=[x for x in ('model','rate_limit','quota','balance','image','input','reasoning','effort','xhigh','tool','parallel','store','schema','unsupported','function','api key','token','parameter','required','workspace','role','developer','permission','not found','invalid','free','string') if x in err]
                            try:
                                detail=json.loads(err)
                                errbody=detail.get("error") or detail
                                code=str(errbody.get("code") or errbody.get("type"))
                                if not re.fullmatch("[a-z_][a-z0-9_.]{0,66}",code):code="unknown"
                            except Exception:code="unknown"
                            tags=[w for w in ("free_tier","freetier","overdue","overdraft","overdue-payment","arrearage","unpaid","payment","expired","billing","insufficient","outstanding","delinquent","due to","credit","recharge","exhausted","good standing","deduction","amount","finance","fee","exceeded","stoppage","not available","does not exist","disabled","suspended","unauthorized","context length","service","limit","usage","capacity","欠费","免费","限额","已用完","额度","还款","未开通","余额","限流","服务","充值","到期") if w in err]
                            print("HTTP",resp.status_code,code,','.join(hints+tags),flush=True)
                            if resp.status_code in (401,403):raise Failure('HTTP authorization')
                            if resp.status_code not in [429,502,503,504] or attempt==3:raise Failure("provider HTTP "+str(resp.status_code))
                        else:
                            for line in resp.iter_lines():
                                if line.startswith('data:') and line[5:].strip() not in ('','[DONE]'):
                                    evt=json.loads(line[5:])
                                    if evt.get('type') in ('response.completed','response.created'):
                                        model=evt['response'].get('model')
                                        if model and model!=ENGINE[0]:raise Failure("model mismatch")
                                    if evt.get('type') in ('error','response.failed','response.incomplete'):
                                        err=str(evt).lower()
                                        print('EVENT',evt['type'],[x for x in ('rate','invalid','quota','parameter','tool','reasoning','length','safety','input','token','limit','output') if x in err],flush=True)
                                emitted=True
                                yield line
                            return
            except (httpx.ConnectError,httpx.ConnectTimeout):
                if attempt==3 or emitted:raise
            time.sleep(4*(2**attempt)+random.random())
    return send
