"""What the people of the original can wear. Its table ClothTypeCfg knows an outfit by a number and by the ending of its
picture files, in pinyin; the names an author reads are kept here, those of the protagonist as the shop calls them."""

NAMES = {
    0: '默认服装', 1: '校服', 2: '默认服装', 1101: '围裙',
    2101: '电竞服', 2102: '赛博装', 2103: '毛衣背心', 2201: '围巾', 2202: '大衣', 2203: '项链毛衣', 2301: '便服外套', 2302: '不良装', 2303: '阔脚裤',
    2401: '女仆装', 2402: '马甲', 2403: '棒球服', 2501: '舞台裙', 2502: '汉服', 2503: '风衣', 2601: '欧风裙', 2602: '制服', 2603: '眼镜装', 2604: '制服（二）',
    2605: '白裙', 2606: '蝴蝶裙', 2701: '吊带装', 2702: '水手服', 2703: '运动装', 2801: '汉服', 2802: '森系裙', 2803: '冬装', 2901: '卫衣', 2902: '运动装',
    2903: '牛仔装', 3001: '格纹裙', 3002: '古风装', 3003: '连衣裙',
    3201: '篮球服', 3301: '牛仔裤', 3302: '卫衣', 3303: '杀马特', 3304: '背带裤', 3305: '古风装', 3306: '耳机潮服', 3307: '拜年服', 3308: '海滩服',
    7201: '羽毛球服', 7301: '毛衣裙', 7302: '旗袍', 7303: '背带裤', 7304: 'Y2K装', 7305: '黑白短裙', 7306: '蛋糕裙', 7307: '拜年服', 7308: '多巴胺',
}


def sex(number):
    """1 or 2 for an outfit that only the boy or the girl among the protagonists finds in the shop, or 0."""
    return 0 if number == 3301 else {32: 1, 33: 1, 72: 2, 73: 2}.get(number // 100, 0)


def described(rows):
    """The rows of ClothTypeCfg with the names an author reads, for the window (outfits in app.js)."""
    return {key: {**row, 'label': NAMES.get(int(key)) or f'服装 {key}', 'sex': sex(int(key))} for key, row in rows.items() if isinstance(row, dict) and str(key).isdigit()}


def worn(row, person, ident, grade):
    """Whether this outfit changes how somebody looks at school stage 0 or 1: CfgExtension.GetRoleUrlName, L2DModel.SetCloth. The same in outfits, app.js."""
    if ident not in map(int, row.get('roles') or []):
        return False
    live = any(person.get('l2d2' if grade else 'l2d') or [])
    stage = grade if live or person.get('url') else 1
    blend = [int(n) for n in row.get('blend') or []]
    still = str(next(iter(person.get('url2' if stage else 'url') or []), '')).replace('\\', '/').lower()
    if not live and (not still or still.startswith(('mods/', 'textures/', 'studentagestudio/'))):
        return False  # a picture of the mod's own has no other version of itself
    if not blend:
        return ident != 0 and not live and bool(row.get('name'))  # the protagonist is drawn as a moving figure, for which such a row has nothing
    return (blend[1] if stage and len(blend) > 1 else blend[0]) > 0
