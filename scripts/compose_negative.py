#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""负面提示词分层合成

读 assets/negative-layers.json，按「基础层 → 风格层移除 → 题材层 → 类型层移除 →
类型层追加 → 风格层追加 → 版式层」合成一条负向词串。解决词表互相打架：动物的图不该
被「真实动物」压、多人图不该被「多余人物」压、整合图的标注位不该被「画面文字」一刀切、
写实画风不该被「真人实拍质感」压。

画风词条唯一真源在 assets/style-presets.json，本脚本只按 id 取用，不存第二份。

用法:
  python compose_negative.py --type 角色 [--genre 民俗惊悚] [--layout 整合图] [--style guoman3d]
  python compose_negative.py --type 动物 --layout 底库图 --style film_real --out 负向_动物底库.txt
  python compose_negative.py --list           # 列出可用类型／题材／版式／画风
  python compose_negative.py --check          # 自检所有画风×类型×版式×题材，报冲突与重复

退出码: 0 正常 / 2 类型、题材或画风未登记
"""
import argparse
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYERS_REL = os.path.join('assets', 'negative-layers.json')
STYLES_REL = os.path.join('assets', 'style-presets.json')

TYPE_ALIAS = {
    '角色': '角色', '人物': '角色', 'C': '角色',
    '动物': '动物', '生物': '动物', 'E': '动物',
    '道具': '道具', 'P': '道具',
    '场景': '场景', 'S': '场景',
    '载具': '载具', 'V': '载具',
    '多人': '多人', 'M': '多人',
    '风险': '风险', 'R': '风险',
    '泛资产': '泛资产',
}

LAYOUT_ALIAS = {
    '整合图': '整合图', 'board': '整合图',
    '骨架图': '骨架图', 'skeleton': '骨架图',
    '底库图': '底库图', 'base': '底库图',
    '视频镜头': '视频镜头', 'shot': '视频镜头', '分镜': '视频镜头',
}


def load(path=''):
    p = path or os.path.join(BASE, LAYERS_REL)
    if not os.path.isfile(p):
        print('负向词分层表不存在: %s' % p, file=sys.stderr)
        sys.exit(2)
    return json.load(open(p, encoding='utf-8'))


def load_styles(path=''):
    p = path or os.path.join(BASE, STYLES_REL)
    if not os.path.isfile(p):
        print('画风预设表不存在: %s' % p, file=sys.stderr)
        sys.exit(2)
    return json.load(open(p, encoding='utf-8'))


def resolve_style(styles, style=''):
    presets = styles['预设']
    sid = style or styles.get('使用规则', {}).get('默认值', 'guoman3d')
    if sid not in presets:
        print('画风未登记: %s（可用: %s）' % (sid, '、'.join(presets)), file=sys.stderr)
        sys.exit(2)
    return sid, presets[sid]


def compose(data, typ, genre='', layout='', style='', styles=None):
    base = list(data['基础层']['词条'])
    tl = data['题材层']
    genre = genre or tl.get('默认题材', '不限')
    if genre not in tl['预设']:
        print('题材未登记: %s（可用: %s）' % (genre, '、'.join(tl['预设'])), file=sys.stderr)
        sys.exit(2)
    genre_words = list(tl['预设'][genre])

    tdef = data['类型层'].get(typ)
    if tdef is None:
        print('类型未登记: %s（可用: %s）' % (
            typ, '、'.join(k for k in data['类型层'] if k != '说明')), file=sys.stderr)
        sys.exit(2)

    if styles is None:
        styles = load_styles()
    sid, sdef = resolve_style(styles, style)
    style_removed = list(sdef.get('负向移除', []))
    style_words = list(sdef.get('负向追加', []))

    removed = set(tdef.get('移除', []))
    removed |= set(style_removed)
    layout_def = data['版式层'].get(layout, {}) if layout else {}
    if isinstance(layout_def, list):
        layout_def = {'移除': [], '追加': layout_def}
    removed |= set(layout_def.get('移除', []))
    layout_words = list(layout_def.get('追加', []))

    seq = []
    for group in (base, genre_words, tdef.get('追加', []), style_words, layout_words):
        for w in group:
            if w in removed or w in seq:
                continue
            seq.append(w)
    # 末项归一：S5 以「无意义字符」作为末项校验锚点
    if '无意义字符' in seq:
        seq.remove('无意义字符')
    seq.append('无意义字符')
    return seq, removed, genre, sid


def fmt(seq, sep='、'):
    return sep.join(seq)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--type', default='', help='资产类型：角色/动物/道具/场景/载具/多人/风险/泛资产，也接受单字母代号')
    ap.add_argument('--genre', default='', help='题材；缺省取分层表的默认题材')
    ap.add_argument('--layout', default='', help='版式：整合图/骨架图/底库图/视频镜头；留空则不加版式层')
    ap.add_argument('--style', default='', help='画风预设 id（见 assets/style-presets.json）；缺省取预设表默认值 guoman3d')
    ap.add_argument('--out', default='', help='把合成结果写入该 txt')
    ap.add_argument('--layers', default='', help='分层表路径，缺省取包内 assets/negative-layers.json')
    ap.add_argument('--styles-file', default='', help='画风预设表路径，缺省取包内 assets/style-presets.json')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--check', action='store_true', help='全部画风×类型×版式×题材自检')
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    data = load(args.layers)
    styles = load_styles(args.styles_file)

    if args.list:
        print('类型: ' + '、'.join(k for k in data['类型层'] if k != '说明'))
        print('题材: ' + '、'.join(data['题材层']['预设']))
        print('版式: ' + '、'.join(k for k in data['版式层'] if k != '说明'))
        print('画风: ' + '、'.join('%s（%s）' % (k, v.get('名称', '')) for k, v in styles['预设'].items()))
        return 0

    if args.check:
        bad = 0
        total = 0
        for sid in styles['预设']:
            for typ in [k for k in data['类型层'] if k != '说明']:
                for layout in ('', '整合图', '骨架图', '底库图', '视频镜头'):
                    for genre in data['题材层']['预设']:
                        total += 1
                        seq, removed, _, _ = compose(data, typ, genre, layout, sid, styles)
                        dup = len(seq) != len(set(seq))
                        # 冲突检查：类型正向依赖的词不许留在负向里
                        clash = [w for w in seq if w in removed]
                        if dup or clash:
                            bad += 1
                            print('冲突 %s/%s/%s/%s 重复=%s 残留=%s' % (
                                sid, typ, layout or '-', genre, dup, clash))
        print('自检完成，组合 %d 个，冲突组合 %d 个' % (total, bad))
        return 0 if bad == 0 else 1

    if not args.type:
        raise SystemExit('必须给 --type，或先用 --list 查看可用值')
    typ = TYPE_ALIAS.get(args.type, args.type)
    layout = LAYOUT_ALIAS.get(args.layout, args.layout) if args.layout else ''
    seq, removed, genre, sid = compose(data, typ, args.genre, layout, args.style, styles)

    text = fmt(seq)
    if args.out:
        open(args.out, 'w', encoding='utf-8').write(text + '\n')
    if not args.quiet:
        print('类型 %s ｜ 题材 %s ｜ 画风 %s ｜ 版式 %s ｜ 词条 %d 项' % (
            typ, genre, sid, layout or '未加版式层', len(seq)))
        print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())