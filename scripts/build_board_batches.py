#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4 批次清单装配：分镜 -> 按镜整合图任务清单

用法:
  python build_board_batches.py --shots <分镜.md> --board-dir <出图目录> \
      --out-dir <批次目录> [--per-batch 20] [--project <项目名>]

输出:
  <out-dir>/批次NN_<类型>整合图_起-止.md
  <out-dir>/_清单索引.json
  <out-dir>/jobs.json

规则:
  1 只认分镜【本镜引用参考图】的 @图N 行，不自行推断
  2 首帧行（上一镜尾帧）不生成任务，也不占 @图号
  3 垫图匹配顺序：引用描述名称 -> 局部编号 -> 回退
  4 分镜局部 P序号 与资料库全局编号可能不一致，以名称匹配为准
"""
import argparse
import json
import os
import re

SHOT_HEAD = re.compile(r'^第(\d+)分镜\|([^|]+)\|([^\n]*)', re.M)
REF_BLOCK = re.compile(r'【本镜引用参考图】\n(.*?)(?=\n【|\Z)', re.S)
REF_LINE = re.compile(r'@图(\d+)＝([^\n]+)')
CHARS_BLOCK = re.compile(r'【人物设定】\n(.*?)(?=\n【|\Z)', re.S)
ENV_BLOCK = re.compile(r'【场景环境】\n(.*?)(?=\n【|\Z)', re.S)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TYPE_REL = os.path.join('assets', 'asset-types.json')

# 资产类型注册表：由 assets/asset-types.json 驱动，代号单字母，题材无关
TYPE_DEF = {}
CODE_TO_NAME = {}
FALLBACK_SKELETON = '版式骨架图_角色版.png'
FALLBACK_NAME_TPL = '镜{n}-{code}{c}整合图.png'
TYPE_MAP_PATH = ''


def load_type_map(path=''):
    """载入资产类型注册表。表缺失时退回内置类型，保证换环境也能跑。"""
    global TYPE_DEF, CODE_TO_NAME, FALLBACK_SKELETON, FALLBACK_NAME_TPL, TYPE_MAP_PATH
    p = path or os.path.join(BASE, TYPE_REL)
    data = {}
    if os.path.isfile(p):
        data = json.load(open(p, encoding='utf-8'))
        TYPE_MAP_PATH = p
    TYPE_DEF, CODE_TO_NAME = {}, {}
    for it in data.get('类型', []):
        code = str(it.get('代号', '')).strip().upper()
        name = str(it.get('名称', '')).strip()
        if not name:
            continue
        TYPE_DEF[name] = {'代号': code, '说明': it.get('说明', ''),
                          '骨架图': it.get('骨架图', ''), '命名': it.get('命名', ''),
                          '出整合图': bool(it.get('出整合图', True))}
        if code:
            CODE_TO_NAME[code] = name
    FALLBACK_SKELETON = data.get('默认骨架图') or FALLBACK_SKELETON
    FALLBACK_NAME_TPL = data.get('默认命名') or FALLBACK_NAME_TPL
    if not TYPE_DEF:
        builtin = [('角色', 'C', '', ''), ('动物', 'E', '', ''),
                   ('道具', 'P', '', ''), ('场景', 'S', '', '镜{n}-场景整合图.png'),
                   ('多人', 'M', '版式骨架图_多人版.png', '镜{n}-多人整合图.png')]
        for name, code, skel, tpl in builtin:
            TYPE_DEF[name] = {'代号': code, '说明': '', '骨架图': skel,
                              '命名': tpl, '出整合图': True}
            CODE_TO_NAME[code] = name


def type_meta(typ):
    return TYPE_DEF.get(typ, {})


def classify_ref(desc):
    """从 @图N 引用描述判定资产类型。任何写法都返回条目，绝不静默丢弃。"""
    if re.search(r'镜\d+-(?:三人|多人)整合图', desc):
        return {'类型': '多人', '代号': 'M', '局部编号': '', '识别告警': ''}
    m = re.search(r'镜\d+-([A-Z])(\d+)整合图', desc)
    if m:
        code, loc = m.group(1), m.group(1) + m.group(2)
        name = CODE_TO_NAME.get(code)
        if name:
            return {'类型': name, '代号': code, '局部编号': loc, '识别告警': ''}
        return {'类型': code, '代号': code, '局部编号': loc,
                '识别告警': '代号 %s 未在资产类型注册表登记，按泛资产兜底（骨架图取默认版）' % code}
    if re.search(r'镜\d+-(?:场景)?整合图', desc):
        return {'类型': '场景', '代号': 'S', '局部编号': '', '识别告警': ''}
    m = re.search(r'镜\d+-([^\s，,（()）]+)整合图', desc)
    if m:
        tag = m.group(1)
        return {'类型': tag, '代号': '', '局部编号': '',
                '识别告警': '整合图命名「%s」未匹配代号规则，按泛资产兜底' % tag}
    return None


def name_of(typ, code, num, loc):
    d = type_meta(typ)
    tpl = d.get('命名')
    c = loc[1:] if (loc and loc[0].isalpha()) else ''
    if not tpl:
        code = code or d.get('代号')
        if not code:
            # 无代号泛资产：沿用分镜写法，避免同镜多条泛资产重名
            return '镜{n}-{类型}整合图.png'.format(n=num, 类型=typ)
        tpl = FALLBACK_NAME_TPL
    return tpl.format(n=num, c=c, code=code or d.get('代号') or '', 类型=typ)


def skeleton_of(typ):
    return type_meta(typ).get('骨架图') or FALLBACK_SKELETON


def split_shots(text):
    marks = [(m.start(), int(m.group(1))) for m in SHOT_HEAD.finditer(text)]
    out = []
    for i, (pos, num) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out.append((num, text[pos:end]))
    return out


def parse_refs(body):
    m = REF_BLOCK.search(body)
    if not m:
        return [], None
    refs, first_frame = [], None
    for num, desc in REF_LINE.findall(m.group(1)):
        desc = desc.strip()
        if '首帧' in desc or '尾帧' in desc:
            first_frame = {'位次': int(num), '描述': desc}
            continue
        hit = classify_ref(desc)
        if hit:
            hit['引用原文'] = desc
            hit['位次'] = int(num)
            refs.append(hit)
    return refs, first_frame


def index_base(board_dir):
    idx, allfiles = {}, []
    if not os.path.isdir(board_dir):
        return idx, allfiles
    for f in os.listdir(board_dir):
        if '底库图' not in f and '底库定妆图' not in f:
            continue
        allfiles.append(f)
        m = re.match(r'^([A-Z]\d+)', f)
        if m:
            idx.setdefault(m.group(1), []).append(f)
    return idx, allfiles


def state_of(desc):
    m = re.search(r'状态版本\d+', desc)
    return m.group(0) if m else ''


def labels_of(desc):
    """引用描述括号内的标签，按 · 切成多段，长段优先"""
    m = re.search(r'[（(]([^）)]+)[）)]', desc)
    if not m:
        return []
    seg = [s.strip() for s in re.split(r'[·・]', m.group(1)) if s.strip()]
    return sorted(seg, key=len, reverse=True)


def pick_by_name(desc, allfiles, prefixes, state):
    """名称匹配: 文件名同时含某标签段 + 前缀 + 状态版本优先"""
    for seg in labels_of(desc):
        if len(seg) < 2:
            continue
        hit = [f for f in allfiles
               if f[0] in prefixes and seg in f]
        if hit:
            if state:
                s = [f for f in hit if state in f]
                if s:
                    return sorted(s)[0]
            return sorted(hit)[0]
    return None


def pick_by_id(loc, idx, state):
    cands = idx.get(loc, [])
    if not cands:
        return None
    if state:
        s = [f for f in cands if state in f]
        if s:
            return sorted(s)[0]
    return sorted(cands)[0]


def pick_scene(body, scene_id, idx, allfiles, desc):
    f = pick_by_name(desc, allfiles, ('S',), '')
    if f:
        return f
    f = pick_by_id(scene_id, idx, '')
    if f:
        return f
    m = ENV_BLOCK.search(body)
    if m:
        parts = [p.strip() for p in re.split(r'[｜·]', m.group(1)) if p.strip()]
        for seg in sorted([p for p in parts if 2 < len(p) < 20], key=len, reverse=True):
            hit = [x for x in allfiles if x.startswith('S') and seg in x]
            if hit:
                return sorted(hit)[0]
    return None


def multi_chars(body):
    m = CHARS_BLOCK.search(body)
    text = m.group(1) if m else body
    ids = []
    for cid in re.findall(r'\b([A-Z]\d{2})\b', text):
        if cid not in ids:
            ids.append(cid)
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', required=True)
    ap.add_argument('--board-dir', default='')
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--per-batch', type=int, default=20)
    ap.add_argument('--project', default='')
    ap.add_argument('--type-map', default='', help='资产类型注册表路径，缺省取包内 assets/asset-types.json')
    args = ap.parse_args()
    load_type_map(args.type_map)
    text = open(args.shots, encoding='utf-8').read()
    shots = split_shots(text)
    idx, allfiles = index_base(args.board_dir)

    jobs, warnings, skipped = [], [], []
    for num, body in shots:
        refs, first_frame = parse_refs(body)
        ms = re.search(r'\b(S\d{2})\b', body)
        scene_id = ms.group(1) if ms else ''
        seen = set()
        for r in refs:
            key = (num, r['类型'], r['局部编号'])
            if key in seen:
                warnings.append({'镜号': num, '类型': r['类型'],
                                 '编号': r['局部编号'],
                                 '问题': '同镜同资产重复引用，已合并'})
                continue
            seen.add(key)
            if not type_meta(r['类型']).get('出整合图', True):
                skipped.append({'镜号': num, '类型': r['类型'], '编号': r['局部编号'],
                                '引用原文': r['引用原文'],
                                '原因': '该类型不出整合图（注册表 出整合图=false）'})
                continue
            if r.get('识别告警'):
                warnings.append({'镜号': num, '类型': r['类型'],
                                 '编号': r['局部编号'], '问题': r['识别告警']})
            desc = r['引用原文']
            loc = r['局部编号']
            state = state_of(desc)
            pads, missing = [], []
            scene = pick_scene(body, scene_id, idx, allfiles,
                               desc if r['类型'] == '场景' else '')

            if r['类型'] == '多人':
                got = 0
                for cid in multi_chars(body):
                    b = pick_by_id(cid, idx, '')
                    if b:
                        pads.append(b)
                        got += 1
                if got < 2:
                    missing.append('多人整合图缺角色定妆图（已匹配 %d 张）' % got)
                if scene:
                    pads.append(scene)
            elif r['类型'] == '场景':
                if scene:
                    pads.append(scene)
                else:
                    missing.append('场景底库图（%s）' % (scene_id or '未识别'))
            else:
                pre = r.get('代号') or ''
                b = None
                if len(pre) == 1 and pre.isalpha():
                    b = pick_by_name(desc, allfiles, (pre,), state) or pick_by_id(loc, idx, state)
                if b:
                    pads.append(b)
                else:
                    missing.append('%s 底库图' % (loc or desc.split('（')[0]))
                if scene:
                    pads.append(scene)

            jobs.append({
                '镜号': num,
                '类型': r['类型'],
                '局部编号': loc,
                '全局编号': '',
                '导出命名': name_of(r['类型'], r.get('代号', ''), num, loc),
                '骨架图': skeleton_of(r['类型']),
                '类型代号': r.get('代号', ''),
                '垫图': pads,
                '垫图_缺失': missing,
                '状态版本': state,
                '本镜状态': labels_of(desc)[0] if labels_of(desc) else '',
                '引用原文': desc,
                '首帧声明': (first_frame or {}).get('描述', ''),
                '批次': 0,
            })

    jobs.sort(key=lambda j: (j['镜号'], j['类型']))
    for i, j in enumerate(jobs):
        j['批次'] = i // args.per_batch + 1

    os.makedirs(args.out_dir, exist_ok=True)
    json.dump(jobs, open(os.path.join(args.out_dir, 'jobs.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    by_batch = {}
    for j in jobs:
        by_batch.setdefault(j['批次'], []).append(j)

    summary = {}
    for j in jobs:
        summary[j['类型']] = summary.get(j['类型'], 0) + 1

    for b, items in sorted(by_batch.items()):
        typ = items[0]['类型']
        a, z = items[0]['镜号'], items[-1]['镜号']
        L = ['# 批次%02d_%s整合图_%d-%d' % (b, typ, a, z), '']
        L.append('- 条目数：%d ｜ 骨架：%s' % (len(items), items[0]['骨架图']))
        L.append('- 项目：%s' % (args.project or '（未填写）'))
        L.append('')
        for k, it in enumerate(items, 1):
            L.append('## [%d/%d] %s' % (k, len(items), it['导出命名']))
            L.append('')
            L.append('- 镜号 %d ｜ %s ｜ 局部编号 %s ｜ 状态 %s'
                     % (it['镜号'], it['类型'], it['局部编号'] or '—',
                        it['状态版本'] or '—'))
            pads = ' → '.join(['@图1＝%s' % it['骨架图']] +
                              ['@图%d＝%s' % (i + 2, p) for i, p in enumerate(it['垫图'])])
            L.append('- 垫图：%s' % pads)
            if it['垫图_缺失']:
                L.append('- **缺垫图：%s（回 S3 补图，本条暂不可执行）**'
                         % '、'.join(it['垫图_缺失']))
            L.append('- 首帧声明：%s' % (it['首帧声明'] or '本镜即首帧/无首帧'))
            L.append('- 导出命名：`%s`' % it['导出命名'])
            L.append('')
        open(os.path.join(args.out_dir, '批次%02d_%s整合图_%d-%d.md' % (b, typ, a, z)),
             'w', encoding='utf-8').write('\n'.join(L))

    out = {
        '项目': args.project,
        '镜数': len(shots),
        '批次大小': args.per_batch,
        '总条目数': len(jobs),
        '分类统计': summary,
        '批次数': len(by_batch),
        '批次范围': [{'批次': b, '类型': v[0]['类型'], '起': v[0]['镜号'],
                      '止': v[-1]['镜号'], '条目数': len(v)}
                     for b, v in sorted(by_batch.items())],
        '缺垫图条目数': sum(1 for j in jobs if j['垫图_缺失']),
        '缺垫图明细': [{'镜号': j['镜号'], '导出命名': j['导出命名'],
                        '缺': j['垫图_缺失']} for j in jobs if j['垫图_缺失']],
        '告警': warnings,
        '类型表': TYPE_MAP_PATH or '内置默认类型',
        '类型定义': TYPE_DEF,
        '跳过条目数': len(skipped),
        '跳过条目': skipped,
    }
    json.dump(out, open(os.path.join(args.out_dir, '_清单索引.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    print('分镜数 %d ｜ 总条目 %d ｜ 批次 %d' % (len(shots), len(jobs), len(by_batch)))
    print('分类：' + ' ｜ '.join('%s %d' % (k, v) for k, v in summary.items()))
    print('缺垫图条目 %d 条' % out['缺垫图条目数'])
    for d in out['缺垫图明细'][:8]:
        print('   镜%s %s -> %s' % (d['镜号'], d['导出命名'], '、'.join(d['缺'])))
    if skipped:
        print('跳过 %d 条（该类型不出整合图）' % len(skipped))
    if warnings:
        print('告警 %d 条（见 _清单索引.json）' % len(warnings))


if __name__ == '__main__':
    main()
