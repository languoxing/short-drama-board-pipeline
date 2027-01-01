#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""画风预设展开与自检

读 assets/style-presets.json，做三件事：
  1) 列出全部画风预设，按题材反查可用画风；
  2) 展开某个预设的完整风格块，或只吐「画风前缀」原句，供 A1 画风锁定、A4 底库锚定图、
     A4 整合图、A5 分镜、S5 提示词装配逐字复用；
  3) 自检预设表本身是否写错：字段缺失、移除词打错（移了等于没移）、适配题材与禁配题材
     重叠、题材未登记、某题材无可用画风、前缀里混进占位符。

用法:
  python compose_style.py --list
  python compose_style.py --for-genre 民俗惊悚
  python compose_style.py --style film_real
  python compose_style.py --prefix film_real --out 画风前缀.txt
  python compose_style.py --check

退出码: 0 正常 / 2 画风或题材未登记 / 1 自检有错
"""
import argparse
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLES_REL = os.path.join('assets', 'style-presets.json')
LAYERS_REL = os.path.join('assets', 'negative-layers.json')

REQUIRED_KEYS = ('名称', '定位', '画风前缀', '光色', '材质', '镜头倾向',
                 '适配题材', '禁配题材', '负向移除', '负向追加', '实测状态')


def load_json(p, what):
    if not os.path.isfile(p):
        print('%s不存在: %s' % (what, p), file=sys.stderr)
        sys.exit(2)
    return json.load(open(p, encoding='utf-8'))


def load_styles(path=''):
    return load_json(path or os.path.join(BASE, STYLES_REL), '画风预设表')


def load_layers(path=''):
    return load_json(path or os.path.join(BASE, LAYERS_REL), '负向词分层表')


def get(styles, sid):
    if sid not in styles['预设']:
        print('画风未登记: %s（可用: %s）' % (sid, '、'.join(styles['预设'])), file=sys.stderr)
        sys.exit(2)
    return styles['预设'][sid]


def fmt_block(sid, d):
    lines = []
    lines.append('画风预设：%s（%s）' % (sid, d['名称']))
    lines.append('定位：%s' % d['定位'])
    lines.append('实测状态：%s' % d['实测状态'])
    lines.append('')
    lines.append('【画风前缀·原样展开，不改写、不缩写、不调序、不合并、不省略】')
    lines.append(d['画风前缀'])
    lines.append('')
    lines.append('【光色】%s' % d['光色'])
    lines.append('【材质】%s' % d['材质'])
    lines.append('【镜头倾向】%s' % d['镜头倾向'])
    lines.append('【适配题材】%s' % '、'.join(d['适配题材']))
    lines.append('【禁配题材】%s' % ('、'.join(d['禁配题材']) if d['禁配题材'] else '无'))
    lines.append('【负向移除】%s' % ('、'.join(d['负向移除']) if d['负向移除'] else '无'))
    lines.append('【负向追加】%s' % ('、'.join(d['负向追加']) if d['负向追加'] else '无'))
    return '\n'.join(lines)


TPL_OUTLINE = os.path.join('assets', '模板', '原创小说大纲_人设与执行模板_可复用版.md')


def check_templates(styles):
    """默认档 guoman3d 的画风前缀必须与模板里的「常量A」一字不差。
    两边一旦漂移，走默认档时模板出图与新预设口径就不是同一套话，属静默错。
    """
    bad = 0
    p = os.path.join(BASE, TPL_OUTLINE)
    if not os.path.isfile(p):
        print('警 模板不存在，跳过常量A比对: %s' % TPL_OUTLINE)
        return 0
    txt = open(p, encoding='utf-8', newline='').read()
    m = re.search(r'常量A·画风前缀[^\n]*?：\**\s*(.+?)\s*$', txt, re.M)
    if not m:
        print('警 模板里找不到「常量A·画风前缀」，跳过比对')
        return 0
    seg = m.group(1).strip()
    g = styles['预设'].get('guoman3d', {}).get('画风前缀', '').strip()
    if seg != g:
        bad += 1
        print('错 guoman3d 画风前缀与模板「常量A」不一致：模板 %d 字，预设 %d 字，改完必须两边同步' % (
            len(seg), len(g)))
    else:
        print('注 默认档 guoman3d 与模板「常量A」一字不差（%d 字），走默认档可直接沿用模板' % len(seg))
    return bad


NEG_PREFIX = '非无不禁忌免'


def _hit(pos, w):
    """pos 里是否真的把 w 当正向要素写了。排除「非XX／无XX／禁XX」这类否定语境，
    否定词与目标词之间允许夹一个连词（如「禁鱼眼与超广角拉伸」）。
    """
    start = 0
    while True:
        i = pos.find(w, start)
        if i < 0:
            return False
        window = pos[max(0, i - 4):i]
        if not any(c in NEG_PREFIX for c in window):
            return True
        start = i + 1


def check_clash(styles, layers):
    """画风正向句与该片负向词的语义对撞扫描。

    正向说要画、负向说不要，模型收到的是空转指令。已禁配的组合豁免；
    预设里登记为「已知同形词」的豁免（如 guoman3d 首句「CG动漫角色」与基础层「动漫」）。
    """
    bad = 0
    base = layers['基础层']['词条']
    genres = layers['题材层']['预设']
    for sid, d in styles['预设'].items():
        pos = d['画风前缀'] + d['光色'] + d['材质'] + d['镜头倾向']
        same = set(d.get('已知同形词', []))
        removed = set(d.get('负向移除', []))
        for g, negs in genres.items():
            if g == '不限' or g in d['禁配题材']:
                continue
            hits = [w for w in negs if w not in removed and w not in same and _hit(pos, w)]
            if hits:
                bad += 1
                print('错 %s × %s 画风正向与题材负向对撞: %s（要么改画风句，要么把题材加进禁配）' % (
                    sid, g, '、'.join(hits)))
        hits = [w for w in base if w not in removed and w not in same and _hit(pos, w)]
        if hits:
            bad += 1
            print('错 %s 画风正向与基础层负向对撞: %s' % (sid, '、'.join(hits)))
    return bad


def check(styles, layers):
    bad = check_templates(styles)
    bad += check_clash(styles, layers)
    warn = 0
    presets = styles['预设']
    genres = layers['题材层']['预设']

    rule = styles.get('使用规则', {})
    default_id = rule.get('默认值', '')
    if default_id not in presets:
        bad += 1
        print('错：默认画风 %s 不在预设里' % default_id)

    # 负向移除词的落点池：基础层 + 各题材层 + 各类型层追加
    pool = set(layers['基础层']['词条'])
    for g in genres:
        pool |= set(genres[g])
    for k, v in layers['类型层'].items():
        if k == '说明' or not isinstance(v, dict):
            continue
        pool |= set(v.get('追加', []))

    covered = set()
    for sid, d in presets.items():
        miss = [k for k in REQUIRED_KEYS if k not in d]
        if miss:
            bad += 1
            print('错 %s 缺字段: %s' % (sid, '、'.join(miss)))
            continue
        if '◇' in d['画风前缀'] or '◇' in d['光色']:
            bad += 1
            print('错 %s 画风前缀或光色里混进了占位符◇' % sid)
        if not d['画风前缀'].strip():
            bad += 1
            print('错 %s 画风前缀为空' % sid)

        overlap = set(d['适配题材']) & set(d['禁配题材'])
        if overlap:
            bad += 1
            print('错 %s 适配与禁配重叠: %s' % (sid, '、'.join(overlap)))
        unknown = [g for g in d['适配题材'] + d['禁配题材'] if g not in genres]
        if unknown:
            bad += 1
            print('错 %s 题材未登记: %s' % (sid, '、'.join(unknown)))

        dead = [w for w in d['负向移除'] if w not in pool]
        if dead:
            warn += 1
            print('警 %s 移除词不在任何层里，移了等于没移: %s' % (sid, '、'.join(dead)))

        dup = len(d['负向追加']) != len(set(d['负向追加']))
        if dup:
            bad += 1
            print('错 %s 负向追加自身有重复' % sid)
        both = set(d['负向移除']) & set(d['负向追加'])
        if both:
            bad += 1
            print('错 %s 同一词既移除又追加: %s' % (sid, '、'.join(both)))

        for g in d['适配题材']:
            covered.add(g)

    naked = [g for g in genres if g not in covered]
    if naked:
        bad += 1
        print('错 以下题材没有任何画风适配: %s' % '、'.join(naked))

    print('画风自检：预设 %d 个，题材 %d 个，错误 %d 项，告警 %d 项' % (
        len(presets), len(genres), bad, warn))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--style', default='', help='画风预设 id，输出完整风格块')
    ap.add_argument('--prefix', default='', help='画风预设 id，只输出画风前缀原句')
    ap.add_argument('--for-genre', default='', help='按题材反查可用画风')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--out', default='', help='把结果写入该 txt')
    ap.add_argument('--styles-file', default='')
    ap.add_argument('--layers', default='')
    args = ap.parse_args()

    styles = load_styles(args.styles_file)

    if args.list:
        print('默认画风: %s' % styles.get('使用规则', {}).get('默认值', ''))
        for sid, d in styles['预设'].items():
            print('%-14s %-12s 适配: %-28s %s' % (
                sid, d['名称'], '、'.join(d['适配题材']), d['实测状态']))
        return 0

    if args.for_genre:
        layers = load_layers(args.layers)
        g = args.for_genre
        if g not in layers['题材层']['预设']:
            print('题材未登记: %s（可用: %s）' % (g, '、'.join(layers['题材层']['预设'])), file=sys.stderr)
            return 2
        rec, ok, no = [], [], []
        for sid, d in styles['预设'].items():
            label = '%s（%s）' % (sid, d['名称'])
            if g in d['禁配题材']:
                no.append(label)
            elif g in d['适配题材']:
                rec.append(label)
            else:
                ok.append(label)
        print('题材 %s' % g)
        print('  推荐 %d 个：%s' % (len(rec), '、'.join(rec) or '无'))
        print('  可用 %d 个：%s' % (len(ok), '、'.join(ok) or '无'))
        print('  禁配 %d 个：%s' % (len(no), '、'.join(no) or '无'))
        print('  说明：推荐＝该画风已声明适配本题材；可用＝未声明但对撞扫描无冲突，用前按 08-board-qc 出一个角色整合图验；禁配＝正向与题材负向打架，确要使用须在立项卡写明理由。')
        return 0

    if args.check:
        return check(styles, load_layers(args.layers))

    if args.style or args.prefix:
        sid = args.style or args.prefix
        d = get(styles, sid)
        text = d['画风前缀'] if args.prefix else fmt_block(sid, d)
        if args.out:
            open(args.out, 'w', encoding='utf-8').write(text + '\n')
        print(text)
        return 0

    raise SystemExit('给 --list / --for-genre / --style / --prefix / --check 之一')


if __name__ == '__main__':
    sys.exit(main())