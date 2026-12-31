#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1 资产承接门禁机检

用法:
  python check_intake.py --shots <分镜.md> [--manifest <asset-manifest.json>]
                         [--assets <资产资料库.md>] [--report <输出.json>]

检查四件事:
  1 分镜必需段落是否齐全
  2 每镜首帧类型是否已声明
  3 分镜内资产编号是否与资料库冲突（提供 --assets 时）
  4 快照文件 SHA256 是否与清单一致（提供 --manifest 时）

退出码 0 通过，1 不通过。
"""
import argparse
import hashlib
import json
import os
import re
import sys

# 技能根目录：本脚本位于 <技能根>/scripts/，清单内的相对路径一律以此为基准，
# 任何克隆位置都可校验，不依赖本机或外部绝对路径。
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED = [
    '场景环境', '人物设定', '本镜引用参考图', '完整动作流程',
    '全局负面提示词', '专属负面提示词', '运镜设计', '声纹锁定',
]
OPTIONAL = ['尾帧与下镜铺垫', '穿帮与连贯性', '钩子设计', '全程无背景音乐']
SHOT_HEAD = re.compile(r'^第(\d+)分镜\|([^|]+)\|([^\n]*)', re.M)
FIRST_FRAME = re.compile(r'@图(\d+)＝([^\n]*首帧[^\n]*)')


# 文本类扩展名：clone 后被 git 换行策略改写（LF<->CRLF）时，可用归一化哈希兜底
TEXT_EXT = {'.md', '.json', '.py', '.ps1', '.txt', '.yaml', '.yml', '.csv'}


def sha256(path, normalize=False):
    with open(path, 'rb') as fp:
        data = fp.read()
    if normalize:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def split_shots(text):
    marks = [(m.start(), int(m.group(1)), m.group(3)) for m in SHOT_HEAD.finditer(text)]
    out = []
    for i, (pos, num, tail) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out.append((num, tail, text[pos:end]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', required=True)
    ap.add_argument('--manifest', default='')
    ap.add_argument('--assets', default='')
    ap.add_argument('--report', default='')
    args = ap.parse_args()

    report = {'分镜数': 0, '段落缺失': [], '首帧未声明': [],
              '尾帧段缺失': [], '编号冲突': [], '快照校验': [], '通过': True}

    if not os.path.exists(args.shots):
        print('错误：找不到分镜文件 %s' % args.shots)
        print('提示：--shots 指向项目侧分镜全文，不属于本技能包内容。')
        sys.exit(2)
    text = open(args.shots, encoding='utf-8').read()
    shots = split_shots(text)
    report['分镜数'] = len(shots)

    # 1 段落完整性
    for num, tail, body in shots:
        missing = [k for k in REQUIRED if ('【%s】' % k) not in body]
        if missing:
            report['段落缺失'].append({'镜号': num, '缺': missing})
        lack2 = [k for k in OPTIONAL if ('【%s】' % k) not in body]
        if '尾帧与下镜铺垫' in lack2:
            report['尾帧段缺失'].append(num)
        # 2 首帧声明（"无首帧""本镜即首帧"均视为已声明）
        if not FIRST_FRAME.search(body) and '无首帧' not in body and '本镜即首帧' not in body:
            report['首帧未声明'].append(num)

    # 3 编号冲突
    if args.assets and os.path.exists(args.assets):
        at = open(args.assets, encoding='utf-8').read()
        lib = set(re.findall(r'\b([CEPSR]\d{2})\b', at))
        used = set()
        for _, _, body in shots:
            used |= set(re.findall(r'\b([CEPSR]\d{2})\b', body))
        unknown = sorted(used - lib)
        if unknown:
            report['编号冲突'].append(
                {'问题': '分镜引用了资料库中不存在的编号', '编号': unknown})

    # 4 快照 SHA256（相对路径基于技能根解析，绝对路径也兼容）
    if args.manifest and os.path.exists(args.manifest):
        man = json.load(open(args.manifest, encoding='utf-8'))
        for e in man.get('条目', []):
            p = e.get('包内路径') or e.get('快照路径', '')
            if not os.path.isabs(p):
                p = os.path.join(BASE, p)
            if not os.path.exists(p):
                report['快照校验'].append(
                    {'文件': os.path.basename(p), '状态': '缺失'})
                continue
            cur = sha256(p)
            ok = cur == e.get('sha256')
            note = ''
            if not ok and os.path.splitext(p)[1].lower() in TEXT_EXT:
                # git clone 后换行被改写时，归一化后仍一致即视为通过
                if sha256(p, normalize=True) == e.get('sha256'):
                    ok, note = True, '换行符差异，归一化后一致'
            report['快照校验'].append({
                '文件': os.path.basename(p),
                '状态': '一致' if ok else '哈希不符',
                **({'备注': note} if note else {}),
            })

    report['通过'] = not (report['段落缺失'] or report['编号冲突'] or
                          any(s['状态'] != '一致' for s in report['快照校验']))

    print('分镜数 %d' % report['分镜数'])
    print('段落缺失 %d 镜' % len(report['段落缺失']))
    if report['段落缺失'][:5]:
        for x in report['段落缺失'][:5]:
            print('  镜%s 缺: %s' % (x['镜号'], '、'.join(x['缺'])))
    print('首帧未声明 %d 镜 %s' % (len(report['首帧未声明']),
                              report['首帧未声明'][:10]))
    print('尾帧段缺失 %d 镜 %s' % (len(report['尾帧段缺失']),
                              report['尾帧段缺失'][:10]))
    print('编号冲突 %d 组' % len(report['编号冲突']))
    bad = [s for s in report['快照校验'] if s['状态'] != '一致']
    print('快照校验：%d 项，异常 %d 项' % (len(report['快照校验']), len(bad)))
    for b in bad:
        print('  %s -> %s' % (b['文件'], b['状态']))
    print('结论：%s' % ('通过' if report['通过'] else '不通过'))

    if args.report:
        json.dump(report, open(args.report, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=2)
        print('报告已写 %s' % args.report)
    sys.exit(0 if report['通过'] else 1)


if __name__ == '__main__':
    main()
