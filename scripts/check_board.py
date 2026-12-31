#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S7 整合图 QC 机检（可自动化的部分）

用法:
  python check_board.py --dir <出图目录> [--width 2720 --height 1536]
                        [--expect 339] [--report <报告.json>]

检出项:
  1 命名不合规 / 带版本后缀残留
  2 同名多版本（应只留 1 张）
  3 尺寸与 S0 画幅不符
  4 0 字节文件
  5 命名类型无法归类
  6 总数与预期不符

无法机检（需目视）: 六格是否留空、主视图是否多人物、是否混入真人手、HEX 位置。
"""
import argparse
import json
import os
import re
import struct
import sys

NAME_OK = re.compile(r'^镜(\d+)-(C\d+|P\d+|场景|多人)整合图(?:[-_（(]?\d*)?\.png$')
CLASSIFY = re.compile(r'^镜\d+-(C\d+|P\d+|场景|多人)整合图')


def png_size(path):
    with open(path, 'rb') as fp:
        head = fp.read(33)
    if len(head) < 33 or head[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    return struct.unpack('>II', head[16:24])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--width', type=int, default=0)
    ap.add_argument('--height', type=int, default=0)
    ap.add_argument('--expect', type=int, default=0)
    ap.add_argument('--report', default='')
    args = ap.parse_args()

    rep = {'目录': args.dir, '命中文件': 0, '命名不合规': [], '多版本残留': [],
           '尺寸不符': [], '零字节': [], '无法归类': [], '分类统计': {},
           '结论': '通过'}
    if not os.path.isdir(args.dir):
        raise SystemExit('目录不存在: %s' % args.dir)

    files = [f for f in os.listdir(args.dir) if f.lower().endswith('.png')
             and '整合图' in f]
    rep['命中文件'] = len(files)

    keymap = {}
    for f in sorted(files):
        p = os.path.join(args.dir, f)
        if os.path.getsize(p) == 0:
            rep['零字节'].append(f)
            continue

        cls = CLASSIFY.match(f)
        if not cls:
            rep['无法归类'].append(f)
        else:
            k = cls.group(1)
            k = '角色' if k.startswith('C') else '道具' if k.startswith('P') else k
            rep['分类统计'][k] = rep['分类统计'].get(k, 0) + 1

        if not NAME_OK.match(f):
            rep['命名不合规'].append(f)

        base = re.sub(r'([-_（(]?\d*)?\.png$', '', f)
        keymap.setdefault(base, []).append(f)

        if args.width and args.height:
            sz = png_size(p)
            if not sz:
                rep['尺寸不符'].append({'文件': f, '实际': '非 PNG 或无法解析'})
            elif sz != (args.width, args.height):
                rep['尺寸不符'].append({'文件': f, '实际': '%dx%d' % sz,
                                    '期望': '%dx%d' % (args.width, args.height)})

    for base, lst in keymap.items():
        if len(lst) > 1:
            rep['多版本残留'].append({'基名': base, '文件': lst})

    if args.expect and len(files) != args.expect:
        rep['结论'] = '不通过'

    bad = (rep['零字节'] or rep['无法归类'] or rep['命名不合规'] or
           rep['多版本残留'] or rep['尺寸不符'])
    if bad:
        rep['结论'] = '不通过'

    print('目录 %s' % args.dir)
    print('命中整合图 %d 张 ｜ 分类 %s' % (len(files), rep['分类统计']))
    for k in ['零字节', '无法归类', '命名不合规', '尺寸不符', '多版本残留']:
        v = rep[k]
        print('%s：%d' % (k, len(v)))
        for x in v[:8]:
            print('   ', x)
    if args.expect:
        print('总数校验：实际 %d ／ 期望 %d' % (len(files), args.expect))
    print('结论：%s（六格留空等需目视）' % rep['结论'])

    if args.report:
        json.dump(rep, open(args.report, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=2)
        print('报告已写 %s' % args.report)
    sys.exit(0 if rep['结论'] == '通过' else 1)


if __name__ == '__main__':
    main()
