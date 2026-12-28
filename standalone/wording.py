"""What the system, a library or a service says in English is put into Chinese before anybody reads it: known causes are named, for the rest
it is only said that something was not done. The original belongs into the error log: keep() writes it there. desk-words.js does the same in
the window; both are held against tests/wording-cases.json."""
import builtins
import errno
import json
import re
import threading
import time

HAN = re.compile('[\u3400-\u9fff]')
PLAIN = '操作未完成，请重试。详细原因已写入错误日志。'
UNKNOWN = '原因未能识别，详见错误日志'
# What an English sentence is known by: the class of an error, or one of the small words. Names alone are none: Claude Code, GPT-6.3 Astra.
# re.A: a word ends where Chinese begins, as it does for the regular expressions of the window.
SPOKEN = re.compile(r"\b(?:is|are|was|were|be|been|not|no|a|an|the|to|of|for|in|at|on|by|with|from|as|and|or|but|if|while|during|this|that|it|its|you|your|we|can|cannot|can't|could|couldn't|did|didn't|does|doesn't|don't|has|have|had|must|should|will|would|please|failed|failure|fails|error|errors|invalid|illegal|fail|fault|busy|unable|expected|unexpected|undefined|null|denied|refused|found|missing|unknown|unsupported|aborted|exceeded|timeout|timed|required|exists|empty|bad|wrong|too|already|only|try|again"
                    r"|incorrect|provided|expecting|unterminated|returned|exited|closed|broken|corrupt|corrupted|truncated|incomplete|mismatch|expired|unauthorized|forbidden|overloaded|unavailable|insufficient|exceeds|reached|disconnected|suspended|disabled|rejected|terminated|crashed|killed|cancelled|canceled|blocked|interrupted|unreachable|offline|locked|overflow|violation|exception|unexpectedly|deprecated|before|after|without|when|because)\b"
                    r"|\b[A-Z][A-Za-z]*(?:Error|Exception|Warning)\b|\bE(?:ACCES|NOENT|PERM|EXIST|NOSPC|BUSY|IO|PIPE|MFILE|INVAL|NOTFOUND|ADDRINUSE|CONNREFUSED|CONNRESET|TIMEDOUT)\b"
                    r"|\b(?:Service|Gateway|Payload|Content|Entity|URI|Method|Length|Precondition|Unprocessable) (?:Unavailable|Time-?out|Too|Not|Required|Failed|Entity|Content)\b"
                    r"|\b(?:net::)?ERR_[A-Z_]+\b|\b(?=[A-Z_]*(?:ERROR|FAILED|LOST|DENIED|REFUSED|OUT_OF_MEMORY|TIMED?_?OUT))[A-Z]+(?:_[A-Z]+)+\b|\[object \w+\]|\bHTTP Error\b"
                    r"|^[\W\d]*(?:Error|Failed|Failure|Invalid|Unable|Cannot|Can't|Could|Unexpected|Unknown|Unsupported|Missing|No|Not|Access|Permission|Request|Internal|Bad|Please|Incorrect|Overloaded|Forbidden|Unauthorized|Timeout|Timed|Aborted|Insufficient|Expecting|Unterminated|Extra data|Illegal|Broken|Remote|Command|Conflict|Exception|Traceback|Fail|Busy|Killed|None|Operation|Connection|Network|Socket|Proxy|Payment|Upgrade|Expectation|Range|Loop|Rate|Quota|Retry|Duplicate|Premature|Interrupted|Cancell?ed|Locked|Gone|Unavailable|Crashed|Panic|Too|You|Your|There|This|Something)\b", re.A)
# One word on its own inside a Chinese text is the name of something, unless it speaks of a fault: “缺少参数：to、from。” stays, “读取失败：timeout” does not.
ALONE = re.compile(r"^\W*(?:[Ff]ailed|[Ff]ailure|[Ee]rrors?|[Ii]nvalid|[Ii]llegal|[Uu]nexpected|undefined|null|[Dd]enied|[Rr]efused|[Uu]nknown|[Uu]nsupported|[Aa]borted|[Ee]xceeded|[Ee]xception|[Cc]onflict|[Ff]ail|[Bb]usy|None|[Tt]imeout|[Oo]verloaded|[Uu]nauthorized|[Ff]orbidden|[Uu]navailable|[Cc]orrupted|[Tt]runcated|[Dd]isconnected|[Tt]erminated)\W*$|\b[A-Z][A-Za-z]*(?:Error|Exception|Warning)\b|\bE[A-Z]{3,}\b|\bERR_[A-Z_]+\b|\b[A-Z]+(?:_[A-Z]+)+\b", re.A)
# Something is missing where a value belongs: the part of the text with it in it is not shown.
LOST = re.compile(r"(?<![\w.])undefined(?![\w.])|\[object \w+\]", re.A)
# A text without a word of Chinese is a name only as long as nothing in it is written like an ordinary word.
ORDINARY = re.compile(r"(?<![\w.\-/])[a-z]{3,}(?![\w.\-/])|\b[a-z]+(?:_[a-z]+)+\b", re.A)
KNOWN = [(re.compile(p, re.I), said) for p, said in (
    (r'failed to fetch|fetch failed|load failed|network ?error|network request failed|err_(?:connection|network|internet|empty)|connection (?:was )?(?:refused|reset|closed|abort|lost|error|failed)|closed connection|econnre|(?:could not|cannot|unable to) connect|socket hang up|getaddrinfo|enotfound|name or service not known|nodename nor servname|network is unreachable|no route to host|broken pipe|epipe|disconnected', '无法连接，请检查网络后重试。'),
    (r'abort|cancell?ed', '操作已取消。'), (r'timed? ?out|etimedout', '等待时间过长，操作已停止，请重试。'),
    (r'quota|no space|enospc|disk (?:is )?full', '存储空间不足，请清理磁盘后重试。'), (r'out of memory|allocation (?:failed|size)|cannot allocate memory', '内存不足，请关闭其他程序后重试。'),
    (r'read-only file system', '磁盘为只读，无法写入。'),
    (r'not ?allowed|not permitted|permission|access (?:is )?denied|eacces|eperm|security ?error|forbidden|unauthori[sz]ed', '没有访问权限，请检查系统设置后重试。'),
    (r'used by another|ebusy|resource busy|resource temporarily unavailable|locked', '文件正被其他程序占用，请关闭后重试。'), (r'not ?found ?error|no such (?:file|device)|enoent|(?:file|device) not found|does not exist|cannot find the', '未找到所需的文件或设备。'),
    (r'not ?supported|unsupported|unable to decode|decod(?:e|ing)|no supported source|media_err|encoding ?error|unidentified image|cannot identify image', '文件格式不受支持，无法读取。'),
    (r'(?<!\.)json|unexpected (?:token|end|non-whitespace)|expecting (?:value|property|[\',":])|unterminated string|extra data', '内容格式有误，无法读取。'),
    (r'truncated|corrupt|broken (?:data|png|file)|premature|invalid data found|not a zip|incorrect header|malformed|not a database', '文件不完整或已损坏，无法读取。'), (r'certificate|ssl|tls', '无法建立安全连接，请检查网络与系统时间。'))]
# What a browser says about a fault of the page itself speaks of “not found” and “not allowed” too, but means neither files nor permissions.
OWN = re.compile(r"failed to execute '\w+' on '(?:node|element|document|html|range|selection|domtoken|css|svg|canvas|character)|circular structure|cyclic structure|object can ?not be found here|didn't interact|user (?:gesture|activation)", re.A | re.I)
SYSTEM = {getattr(errno, name): said for names, said in (
    ('EACCES EPERM', '没有访问权限'), ('ENOENT ENOTDIR', '文件或文件夹不存在'), ('ENOSPC EDQUOT', '磁盘空间不足'), ('EEXIST', '已有同名文件'), ('EROFS', '磁盘为只读'), ('EBUSY EAGAIN EWOULDBLOCK EDEADLK ETXTBSY', '文件正被其他程序占用'),
    ('ENAMETOOLONG', '路径过长'), ('EINVAL', '文件名或路径无效'), ('EMFILE ENFILE', '打开的文件过多'), ('EFBIG', '文件过大'), ('EIO', '磁盘读写出错'), ('ENXIO ENODEV ESTALE', '磁盘或设备已断开'), ('EISDIR', '该位置是文件夹'), ('ENOTEMPTY', '文件夹不为空'), ('EXDEV', '不能跨磁盘移动'), ('ELOOP', '链接指向自身'),
    ('ENOMEM', '内存不足'), ('ENOEXEC', '程序无法在此系统上运行'), ('ECONNREFUSED', '连接被拒绝'), ('ECONNRESET EPIPE ECONNABORTED ENOTCONN', '连接中断'), ('ETIMEDOUT', '连接超时'), ('ENETUNREACH EHOSTUNREACH ENETDOWN EHOSTDOWN EADDRNOTAVAIL', '网络不可用'), ('EADDRINUSE', '端口已被占用')) for name in names.split() if hasattr(errno, name)}
WINDOWS = {**dict.fromkeys((2, 3, 53, 67, 267), '文件或文件夹不存在'), 5: '没有访问权限', 4: '打开的文件过多', 8: '内存不足', 14: '内存不足', 19: '磁盘为只读', 21: '磁盘或设备未就绪', 23: '磁盘读写出错', **dict.fromkeys((32, 33, 1224, 303), '文件正被其他程序占用'), **dict.fromkeys((39, 112), '磁盘空间不足'), **dict.fromkeys((55, 64, 1167), '磁盘或设备已断开'),
           **dict.fromkeys((80, 183), '已有同名文件'), **dict.fromkeys((87, 123, 161), '文件名或路径无效'), **dict.fromkeys((126, 127), '组件或组件所需的文件缺失'), 145: '文件夹不为空', **dict.fromkeys((193, 216), '程序无法在此系统上运行'), 206: '路径过长', **dict.fromkeys((225, 226), '文件被安全软件拦截'), 740: '需要管理员权限', 1314: '没有访问权限', **dict.fromkeys((1392, 1393), '文件不完整或已损坏'), **dict.fromkeys((1450, 1455), '内存不足'),
           10013: '网络访问被系统或安全软件阻止', 10048: '端口已被占用', **dict.fromkeys((10049, 10050, 10051, 10065), '网络不可用'), **dict.fromkeys((10053, 10054), '连接中断'), 10060: '连接超时', 10061: '连接被拒绝', **dict.fromkeys((11001, 11004), '无法找到服务器，请检查网络')}
# By the class of an exception, its own or one it is made from. The first group numbers its errors in a way of its own.
COUNTED = {**dict.fromkeys(('TimeoutError', 'TimeoutExpired', 'timeout'), '等待时间过长'), **dict.fromkeys(('gaierror', 'herror'), '无法找到服务器，请检查网络'), **dict.fromkeys(('SSLEOFError', 'SSLZeroReturnError'), '连接中断'),
           'SSLCertVerificationError': '网站的安全证书无法验证，请检查系统时间与网络', 'SSLError': '无法建立安全连接，请检查网络与系统时间'}
KINDS = {'IncompleteRead': '连接中断，内容不完整', 'ContentTooShortError': '连接中断，内容不完整', 'ConnectionRefusedError': '连接被拒绝', 'ConnectionError': '连接中断', 'InvalidURL': '网址无效', 'HTTPException': '服务器的回应无法识别',
         'MemoryError': '内存不足', 'RecursionError': '内容的嵌套层数过多', 'UnicodeError': '文字编码不是 UTF-8', 'OverflowError': '数值超出范围', 'ImportError': '程序的组件缺失或不完整', 'CalledProcessError': '外部程序未能正常完成',
         **dict.fromkeys(('BadZipFile', 'LargeZipFile', 'BadGzipFile', 'TarError', 'LZMAError', 'zlib.error'), '压缩文件已损坏'), 'UnidentifiedImageError': '图片格式无法识别', 'DecompressionBombError': '图片尺寸过大', 'wave.Error': '音频文件已损坏', 'binascii.Error': '内容编码无效', 'struct.error': '数据不完整',
         'PermissionError': '没有访问权限', 'FileNotFoundError': '文件或文件夹不存在', 'FileExistsError': '已有同名文件', 'BlockingIOError': '文件正被其他程序占用'}
ANSWERS = {400: '服务器不接受此请求', 401: '服务器要求登录', 403: '服务器拒绝访问', 404: '服务器上没有该内容', 408: '服务器响应超时', 410: '服务器上没有该内容', 429: '请求过于频繁', 504: '服务器响应超时'}
# What is wrong with a JSON text, by the beginning of what the reader says about it.
JSON_SAID = (
    ("Expecting ',' delimiter", '缺少逗号「,」：上一项结尾没有用逗号隔开'),
    ("Expecting ':' delimiter", '缺少冒号「:」：字段名后面应该是冒号'),
    ('Expecting property name enclosed in double quotes', '这里应该是带双引号的字段名（可能多写了一个逗号，或少了字段）'),
    ('Expecting value', '这里缺少一个值（可能多写了逗号，或值没有填）'),
    ('Unterminated string starting at', '字符串没有结束的双引号'),
    ('Extra data', '文件结尾之后还有多余内容（例如多了一个大括号或第二份数据）'),
    ('Invalid control character', '字符串里有不能直接出现的换行或控制字符'),
    ('Invalid \\escape', '反斜杠转义写法不正确'),
    ('Invalid \\uXXXX escape', '\\u 转义后面必须是 4 位十六进制'),
    ('Illegal trailing comma', '最后一项之后多写了一个逗号'),
    ('Unexpected UTF-8 BOM', '文件开头有多余的 BOM 标记'),
    ('Exceeds the limit', '数字的位数过多'),
    ('maximum recursion depth', '括号嵌套的层数过多'))


# A table is called by its file in the game: EvtCfg. The author knows it as “事件”, and an entry of it as “事件” 123. The name of the file itself stays,
# and what stands in straight quotes: that is written for the AI tools.
TABLE = re.compile(r'“?(?<![\w./\\"\'-])([A-Z]\w*Cfg)(?![\w./\\"\'-])”?(?: ?#(\d+)(?: · [A-Za-z]\w*)?)?(?: (?=[\u3400-\u9fff]))?', re.A)
_called = {}


def tables(text):
    """The names of tables in a Chinese text as the pages call them."""
    if not _called and TABLE.search(text):
        import gameplay_features
        _called.update({name: schema['label'] for name, schema in gameplay_features.PACKED.items() if HAN.search(schema.get('label') or '')})
    return TABLE.sub(lambda m: f'“{_called.get(m[1]) or m[1] + ".json"}”' + (' ' + m[2] if m[2] else ''), text)


# The name of a file may have blanks in it, as long as nothing but punctuation follows.
SPACED = r"""[^\\/，。；：、（）“”'"\n]{0,80}?\.[A-Za-z][A-Za-z0-9]{1,4}(?=\s*(?:[，。；：、）\n]|$))"""


def _bared(text):
    """Without quoted names, paths and names of files: the English in them says nothing."""
    text = re.sub(r'[“《「][^”》」]*[”》」]', '', text)
    text = re.sub(r'(?<![A-Za-z0-9_:\\/])(?:[A-Za-z]:)?[\\/](?:[^\s，。；：（）“”\\/]+(?: [^\s，。；：（）“”\\/]+){0,5}[\\/])+(?:' + SPACED + r'|[^\s，。；：（）“”]*)', ' ', text)
    text = re.sub(r'(?<![^\s，。；：（）“”])[^\s，。；：（）“”]*[\\/](?:' + SPACED + r'|[^\s，。；：（）“”]*)', ' ', text)  # from the beginning of a word only: a long one without a slash would take seconds
    text = re.sub(r"(^|[，。；：、（\n])(?!\s*(?:error|failed|failure|invalid|unable|cannot|can't|could|unexpected|unknown|unsupported|missing|no|not|access|permission|request|bad|getaddrinfo)\b)" + SPACED, r'\1 ', text, flags=re.A | re.I)
    return re.sub(r'(?<![\w\-])[\w\-]+\.[A-Za-z]\w{1,5}\b', ' ', text, flags=re.A)


def _named(text):
    """Without anything that may be the name of something: also what stands in straight quotes, and Chinese names of files."""
    text = re.sub(r"'.*'|\".*\"", ' ', _bared(text), flags=re.S)
    return re.sub(r"""(?<![^\s'"“”，。；：])[^\s'"“”，。；：]+\.[A-Za-z][A-Za-z0-9]{1,4}(?![A-Za-z0-9])""", ' ', text)


def chinese(text):
    """Whether a text is said in Chinese. What a library complains about often carries a Chinese name, a path or a piece of a file: that does
    not make it Chinese. Neither does a name on its own in front of an English sentence, without any Chinese punctuation."""
    bare = _named(str(text))
    if re.search('[，。；：！？、（）]', bare):
        return bool(HAN.search(str(text)))
    ends = bare.strip()  # begun and closed in Chinese: the English in between is a name
    return bool(HAN.search(bare)) and (bool(HAN.match(ends) and HAN.match(ends[-1])) or not (re.search('(?<![A-Za-z])[A-Za-z]{2,}[ ,:]+[A-Za-z]{2}', bare) and SPOKEN.search(bare)))


def foreign(text):
    """Whether something in a text is said in English."""
    bare = _bared(str(text))
    return bool(SPOKEN.search(bare)) or not chinese(text) and bool(ORDINARY.search(bare))


def known(text):
    """The cause an English text speaks of, as a sentence, or None."""
    return None if OWN.search(text) else next((said for pattern, said in KNOWN if pattern.search(text)), None)


def _cut(text):
    """(the text without its English sentences and the colon in front of them, what was taken out)."""
    out, lost = [], []
    for p in re.split(r'(?<=[。；：，、！？）\n])|(?=[（])', text):
        bare = _bared(p)
        if LOST.search(p) or not HAN.search(_named(p)) and SPOKEN.search(re.sub(r"'[^']*'|\"[^\"]*\"", ' ', bare) if HAN.search(bare) else bare) and (re.search(r'\S\s+\S', p) or ALONE.search(bare)):
            lost.append(bare or p)
            if out:
                out[-1] = re.sub('[：，、（]+$', '' if p.endswith('）') else '。', out[-1]) + ('\n' if p.endswith('\n') else '')
        elif HAN.search(bare) and re.search('[A-Za-z]{2}', bare):
            def inside(m):
                if not SPOKEN.search(_bared(m[2])):
                    return m[0]
                lost.append(m[2])
                return m[1]
            p = re.sub(r"(^|[\u3400-\u9fff：，。；])\s*((?:[A-Za-z][A-Za-z0-9_'’.\-]*[:,]?\s+){2,}[A-Za-z(\['\"][^\u3400-\u9fff：，。；]*)", inside, p)
            out.append(re.sub(r'\s*(?a:\b)(?:[A-Z][A-Za-z]*)?(?:Error|Exception)(?a:\b)[:：]?\s*', lambda m: lost.append(m[0]) or '', p))
        else:
            out.append(p)
    said = re.sub('[：，、]\\s*$', '。', re.sub('([。！？])[。，；：]+', r'\1', re.sub(r'（\s*）', '', ''.join(out)))).strip()
    return said, ''.join(lost)


def words(text, other=PLAIN):
    """A text as the author may read it."""
    raw = re.sub(r'\[(?:WinError|Errno) -?\d+\]\s*', '', str(text or '')).strip()
    if not raw:
        return other
    if not re.search('[A-Za-z]{2}', raw):
        return raw
    if not chinese(raw):
        return known(raw) or other if foreign(raw) else raw
    raw = tables(raw)
    said, lost = _cut(raw)
    if not lost:
        return raw
    why = known(lost)
    if not HAN.search(said):
        return why or other
    return re.sub('[。！？]?$', '。', said, count=1) + why if why and why[:6] not in said and len(said) < 60 else said


def json_fault(error, brief=False):
    """What is wrong with a JSON text, without the place. brief: as part of a sentence."""
    raw = 'maximum recursion depth' if isinstance(error, RecursionError) else str(getattr(error, 'msg', None) or error)
    said = raw if HAN.search(raw) else f'不能使用 {raw} 作为数值' if raw.lstrip('-') in ('NaN', 'Infinity') else next((zh for en, zh in JSON_SAID if raw.startswith(en)), '写法不正确')
    return re.split('[：（]', said)[0] if brief else said


def _half(sentence):
    """A sentence as part of another one: without its full stop, and a known cause without the advice behind it."""
    return sentence.strip().rstrip('。')


def _spoken_by(names, text):
    """The cause by the names of a class, the more special first, and by what it says."""
    return next((KINDS[n] for n in names if n in KINDS), None) or ((said := known(text)) and said.rstrip('。').split('，请')[0])


def _one(error):
    """What an exception says about itself, or None."""
    names = [n for c in type(error).__mro__ for n in (f'{c.__module__}.{c.__name__}', c.__name__)]
    if isinstance(getattr(error, 'message', None), str) and HAN.search(error.message):  # one of the editor's own
        return _half(words(error.message))
    if isinstance(error, json.JSONDecodeError):
        return f'内容不是有效的 JSON（第 {error.lineno} 行第 {error.colno} 列：{json_fault(error, True)}）'
    if said := next((COUNTED[n] for n in names if n in COUNTED), None):
        return said
    if 'HTTPError' in names and getattr(error, 'code', None):
        return f"{ANSWERS.get(error.code) or ('服务器暂时不可用' if error.code >= 500 else '服务器返回错误')}（{error.code}）"
    if isinstance(error, OSError) and (said := WINDOWS.get(getattr(error, 'winerror', None)) or SYSTEM.get(error.errno)):
        return said
    text = str(isinstance(error, OSError) and error.strerror or error).strip()
    return _half(words(text)) if chinese(text) else _spoken_by(names, text)


def why(error, other=UNKNOWN):
    """The cause of an exception as part of a sentence: “没有访问权限”, without a full stop."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(reason := getattr(error, 'reason', None), BaseException):  # urllib wraps what really happened
            error = reason
        elif said := _one(error):
            return said
        else:
            error = error.__cause__
    return other


def told(error, other=PLAIN):
    """An exception as a sentence of its own. What the editor says itself stays as it is."""
    own = getattr(error, 'message', None)
    text = own if isinstance(own, str) else str(error)
    if chinese(text):
        return words(text, other)
    said = why(error, '')
    return said + '。' if said else other


def output(text, other=UNKNOWN):
    """The cause in what a helper process has printed, as part of a sentence. Its last line says it, or one shortly before that speaks of a fault."""
    lines = [x.rstrip() for x in str(text or '').splitlines() if x.strip()][-12:]
    return next(filter(None, (_line(x) for n, x in enumerate(reversed(lines)) if not n or re.match(r'\S', x) and re.search('error|exception|fail|memory|denied', x, re.I))), None) or other


def _line(text):
    """The cause in one line; a Python helper names the class of the error first."""
    line = text.strip()
    kind = re.match(r'((?:\w+\.)*\w*(?:Error|Exception|Expired|BadZipFile|gaierror|error))(?:: |$)', line)
    line = line[kind.end():] if kind else line
    if chinese(line):
        return _half(words(line))
    if number := re.search(r'\[(WinError|Errno) (\d+)\]', line):
        if said := (WINDOWS if number[1] == 'WinError' else SYSTEM).get(int(number[2])):
            return said
    names = [kind[1], kind[1].rpartition('.')[2]] if kind else []
    made = getattr(builtins, names[-1], None) if names else None
    names += [c.__name__ for c in made.__mro__] if isinstance(made, type) else []
    if said := next((said for en, said in JSON_SAID if line.startswith(en)), None):
        return '内容不是有效的 JSON：' + re.split('[：（]', said)[0]
    return next((COUNTED[n] for n in names if n in COUNTED), None) or _spoken_by(names, line)


# What argparse says on the command line.
ARGUMENTS = {'usage: ': '用法：', 'positional arguments': '参数', 'options': '选项', 'show this help message and exit': '显示本说明后退出', '%(prog)s: error: %(message)s\n': '%(prog)s：%(message)s\n',
             'the following arguments are required: %s': '缺少参数：%s', 'unrecognized arguments: %s': '没有参数：%s', 'argument %(argument_name)s: %(message)s': '参数 %(argument_name)s：%(message)s', 'expected one argument': '需要一个值', 'expected at most one argument': '最多一个值',
             'expected at least one argument': '至少一个值', 'ignored explicit argument %r': '不接受值 %r', 'ambiguous option: %(option)s could match %(matches)s': '%(option)s 不明确，可能是 %(matches)s', 'invalid %(type)s value: %(value)r': '值无效：%(value)r', 'not allowed with argument %s': '不能与 %s 同时使用',
             'invalid choice: %(value)r (choose from %(choices)s)': '没有 %(value)r，可写：%(choices)s', 'invalid choice: %(value)r, maybe you meant %(closest)r? (choose from %(choices)s)': '没有 %(value)r，相近的有 %(closest)r；可写：%(choices)s'}


def arguments():
    """argparse asks for each of its own texts through these two names."""
    import argparse
    argparse._ = lambda text: ARGUMENTS.get(text, text)
    argparse.ngettext = lambda one, more, count: '需要 %s 个值' if one == 'expected %s argument' else one if count == 1 else more


# Where the originals go. The service hands in the writer of its error log; without it nothing is written.
keeper = None
_kept, _guard = {}, threading.Lock()


def keep(error, where=''):
    """The original of what is only shown in Chinese goes into the error log, the same one at most once an hour: the log holds the latest
    twenty reports, and a fault that repeats itself must not push the others out. The counterpart of STUDIO_KEEP in the window."""
    text, chain = str(error or '').strip(), [e for e in (error, getattr(error, '__cause__', None), getattr(error, '__context__', None)) if e is not None]
    if keeper is None or not (isinstance(error, BaseException) or text) or isinstance(error, BaseException) and all(HAN.search(str(e)) and not foreign(e) for e in chain):  # the last: nothing in it is put into other words
        return
    now, key = time.monotonic(), type(error).__name__ + text[:300]
    with _guard:
        for old in [k for k, at in _kept.items() if now - at > 3600]:
            del _kept[old]
        if key in _kept or len(_kept) >= 40:
            return
        _kept[key] = now
    try:
        keeper(error if isinstance(error, BaseException) else None, operation=where or '内部操作', detail=text[:8000])
    except Exception:
        pass
