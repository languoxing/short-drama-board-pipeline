#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9 单镜素材包装配

用法:
  python parse_shot.py --shots <分镜.md> --shot 1 --out <素材包.md> \
      [--board-dir <出图目录>] [--first-frame <截帧路径>]

生成七件套骨架：
  1 镜头基本信息（机械填）
  2 参考图清单（机械填，含首帧来源）
  3 分镜正文（逐字复制）
  4 逐节拍动作表（机械抽取）
  5 试跑检查要点（留空，必须人工填本镜真实的坑）
  6 全局负面提示词（逐字复制）
  7 专属负面提示词（逐字复制）
"""
import argparse
import json
import os
import re

SHOT_HEAD = re.compile(r'^第(\d+)分镜\|([^|]+)\|([^\n]*)', re.M)
BEAT = re.compile(r'^(小镜头\d+)\|([^|\n]+)\|([^|\n]+)\|([^|\n]*)\|([^|\n]*)\|([^|\n]*)\|([^|\n]+)\|([^|\n]*)\|([^|\n]*)\|([^|\n]*)', re.M)
REF_LINE = re.compile(r'@图(\d+)＝([^\n]+)')


def sec(body, name):
    m = re.search(r'【' + name + r'】\n(.*?)(?=\n【|\Z)', body, re.S)
    return m.group(1).strip() if m else ''


def strip_k(s, key):
    return s.replace(key + '：', '').strip() if s else ''


def find_shot(text, n):
    marks = [(m.start(), int(m.group(1)), m.group(2), m.group(3))
             for m in SHOT_HEAD.finditer(text)]
    for i, (pos, num, span, tail) in enumerate(marks):
        if num == n:
            end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
            return span.strip(), tail.strip(), text[pos:end].strip()
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', required=True)
    ap.add_argument('--shot', type=int, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--board-dir', default='')
    ap.add_argument('--first-frame', default='')
    ap.add_argument('--jobs', default='')
    args = ap.parse_args()

    text = open(args.shots, encoding='utf-8').read()
    hit = find_shot(text, args.shot)
    if not hit:
        raise SystemExit('未找到第%d分镜' % args.shot)
    span, tail, body = hit

    env = sec(body, '场景环境')
    chars = sec(body, '人物设定')
    refs_raw = sec(body, '本镜引用参考图')
    beats_raw = sec(body, '完整动作流程')

    # 时长与节拍
    m = re.search(r'(\d+)秒', tail)
    dur = m.group(1) + ' 秒' if m else '—'
    m = re.search(r'节拍数：(\d+)', tail)
    beat_n = m.group(1) if m else '—'

    # 入画人物
    if '无人物' in env or '无人物入画' in chars:
        people = '无（纯空镜）'
    else:
        ids = sorted(set(re.findall(r'\b([CE]\d{2})\b', chars)))
        people = '、'.join(ids) if ids else '见【人物设定】'

    # 参考图
    refs = REF_LINE.findall(refs_raw)
    first_decl = ''
    ref_rows = []
    for num, desc in refs:
        desc = desc.strip()
        if '首帧' in desc or '尾帧' in desc:
            first_decl = desc
            src = args.first_frame or '（待截取：前一镜成片末帧）'
            ref_rows.append((int(num), '首帧（来源：%s）' % desc, src))
        else:
            p = ''
            name = desc.split('（')[0].strip()
            if args.board_dir and os.path.isdir(args.board_dir):
                cand = [f for f in os.listdir(args.board_dir)
                        if name.replace('整合图', '') in f or name in f]
                p = os.path.join(args.board_dir, sorted(cand)[0]) if cand else '（未找到对应文件）'
            ref_rows.append((int(num), desc, p or '（未指定目录）'))
    ref_rows.sort()

    # 节拍表
    beat_rows = []
    for g in BEAT.finditer(beats_raw):
        f = [x.strip() for x in g.groups()]
        beat_rows.append((f[0], f[1], strip_k(f[2], '景别'),
                          strip_k(f[4], '人物'), strip_k(f[6], '动作'),
                          strip_k(f[7], '情绪/语速'), strip_k(f[8], '音效')))

    L = []
    L.append('# 单镜试跑素材包｜第%s分镜\n' % args.shot)
    L.append('## 一 镜头基本信息\n')
    L.append('| 项 | 值 |\n| --- | --- |')
    L.append('| 镜号 | 第%s分镜 |' % args.shot)
    L.append('| 时间码 | %s |' % span)
    L.append('| 时长 | %s |' % dur)
    L.append('| 节拍数 | %s |' % beat_n)
    L.append('| 入画人物 | %s |' % people)
    L.append('| 首帧 | %s |' % ('需要，见参考图清单' if first_decl else '不需要，本镜即首帧'))
    L.append('')
    L.append('## 二 参考图清单（位次＝实际传入顺序）\n')
    L.append('| 位次 | 用途 | 文件或来源 |\n| --- | --- | --- |')
    for num, desc, p in ref_rows:
        L.append('| @图%d | %s | %s |' % (num, desc, p))
    L.append('')
    L.append('## 三 分镜正文（逐字，勿改）\n')
    L.append('```text\n' + body + '\n```')
    L.append('')
    L.append('## 四 逐节拍动作表（核对用）\n')
    L.append('| 序 | 时间码 | 景别 | 人物 | 动作 | 情绪 | 音效 |')
    L.append('| --- | --- | --- | --- | --- | --- | --- |')
    for r in beat_rows:
        L.append('| %s |' % ' | '.join(r))
    L.append('')
    L.append('## 五 试跑检查要点\n')
    L.append('> 必须人工填写本镜真实的坑，不写通用套话。写法见 references/10-shot-package.md。\n')
    L.append('- [ ] （待补）')
    L.append('')
    L.append('## 六 全局负面提示词\n')
    L.append('```text\n' + sec(body, '全局负面提示词') + '\n```')
    L.append('')
    L.append('## 七 专属负面提示词\n')
    L.append('```text\n' + sec(body, '专属负面提示词') + '\n```')

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or '.', exist_ok=True)
    open(args.out, 'w', encoding='utf-8').write('\n'.join(L))
    print('已写 %s（%d 字节）' % (args.out, os.path.getsize(args.out)))
    print('节拍 %d 行 ｜ 参考图 %d 项 ｜ 首帧：%s'
          % (len(beat_rows), len(ref_rows), first_decl or '本镜即首帧'))


if __name__ == '__main__':
    main()
