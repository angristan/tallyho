"""Optional token differential against the pinned Tantivy binding; run with -ISB."""

import argparse
import itertools
import json
import random
import subprocess
import sys


LANGUAGES = {"English": "en", "French": "fr", "German": "de", "Spanish": "es", "Italian": "it"}
STOPWORDS = {
    "da": ("Danish", 94), "de": ("German", 231), "en": ("English", 33),
    "es": ("Spanish", 308), "fi": ("Finnish", 229), "fr": ("French", 154),
    "hu": ("Hungarian", 198), "it": ("Italian", 279), "nl": ("Dutch", 101),
    "no": ("Norwegian", 172), "pt": ("Portuguese", 203), "ru": ("Russian", 159),
    "sv": ("Swedish", 114),
}


def german_forms(stress):
    examples = """häuser häusern Straßen Straße groß größer großartig größten größte
        Bäume Liebe lieben arbeiten gearbeitet arbeitest spielst träumst Erlebnisse
        Nissen Erlebnissen schnellsten Freundlichkeit Möglichkeiten Geschwindigkeit
        Gesundheit Heiterkeit Einigkeit Einigung Königinnen Sängerinnen nisses nissen
        Wanderungen Abschließend fröhlich Schönheiten raeume maße HÄUSER ÜBER ẞ UY
        auyau aya aua meyer abig abigkeit abigung abung abas abbst abbbst abbrst
        猫𐐀häuser café äpfel 🐈eltern""".split()
    suffixes = [""] + """e em en ern er es s st est end ung ig ik isch lich heit keit
        igung igend eigung eigend eisch eig eik erlich enlich erheit enheit lichkeit
        igkeit nisse nissen nisses eren eres sten stes esten igkeitser igkeiten""".split()
    bases = ["".join(p) for p in itertools.product("abyuäößUY猫", repeat=3)]
    roots = "a ab abb abab aäa ß aß 🐈a 𐐀aß auya auau ayaya aue ayyy aaaab aebee".split()
    bases.extend(base + ch for base in roots for ch in "abcdefghijklmnopqrstuvwxyzßäüö")
    words = set(examples) | {b + s for b in bases for s in suffixes}
    if stress:
        rng = random.Random(6328)
        alphabet = "abouyaüyäößAYUẞtrmnkigsceheé猫🐈𐐀́"
        for _ in range(65_000):
            words.add("".join(rng.choices(alphabet, k=rng.randrange(1, 21))) + rng.choice(suffixes))
    return sorted(words)


def spanish_forms(stress):
    words = set("""educaciones educacion hablándoselo yéndonos pingüinos CASAS ESCUELAS
        Casas PapÁ dándoselas construyéndolos comiéndoselas leyendolo incluyendolo argüir
        vergüenza guen muy rápidamente lógicamente amablemente nacionalizaciones reproducción
        leyó lleguemos pagué incluyeron comiéramos pequeñas CATÁLOGOS DÁNDOSELO HABLÁNDOSELO
        hablándoselas cantaríamos cánticos jugábamos biología biologías revoluciones influencias
        creativamente efectividades posibilidades educativos atribuyéndoselo atribuyendoselo
        lingüística árbol niños niño países á áéíóúü 𐐀ñándú""".split())
    suffixes = """anza anzas ico ica icos icas ismo ismos able ables ible ibles ista istas
        oso osa osos osas amiento amientos imiento imientos ador adora adores adoras ación
        acion aciones ante antes ancia ancias logía logías logia logias ución ucion uciones
        encia encias amente mente idad idades iva ivo ivas ivos ya ye yan yen yeron yendo yo yó
        yas yes yais yáis yamos aba ada ida ía ara iera ad ed id ase iese aste iste an aban
        ían aran ieran asen iesen aron ieron ado ido ando iendo ió ar er ir as abas adas idas
        ías aras ieras ases ieses ís áis éis abais íais arais ierais aseis ieseis asteis isteis
        ados idos amos ábamos íamos imos áramos iéramos ásemos iésemos en es emos os a o á í ó
        e é ú ü""".split()
    suffixes.extend(x + y for x in ("ar", "er", "ir") for y in "ía ías ían íais íamos é ás á éis án emos".split())
    prefixes = [""] + """a e u au gu agu abgu aagu angü agü argü án baa abc bba áü viv le com
        cant desarroll creativ continu constru llegu sígu pagu distingü lingü dirig ÜñA ɑ́ 猫 𐐀
        éó áéíóúü íüñ ñu ña ü Ü ñ á á año 𐐀àg a𐐀e gener educ rápid nacionaliz""".split()
    prefixes.extend("gener" + x for x in "ic at ativ iv ad os ante able ible abil ación u gu ü".split())
    verbs = "ando iendo ar er ir yendo ándo iéndo ár ér ír yéndo uyendo uyéndo".split()
    pronouns = "me se sela selo selas selos la le lo las les los nos te os".split()
    suffixes.extend(x + y for x in verbs for y in pronouns)
    words.update(p + s for p in prefixes for s in suffixes)
    boundaries = """as os es emos en gué gues guéis yendo yéndolo yendolo yó iéramos
        iendo ándose arlos amientos amente ían""".split()
    for n in range(1, 5):
        for letters in itertools.product("abguüáñy", repeat=n):
            prefix = "".join(letters)
            words.add(prefix)
            words.update(prefix + s for s in boundaries)
    if stress:
        rng = random.Random(4798)
        alphabet = "aeiouáéíóúüñbcdfghjklmnprstvyzÁÉÍÓÚÜÑABCDE猫𐐀́"
        choices = suffixes + [""] * 150
        for _ in range(60_000):
            prefix = "".join(rng.choices(alphabet, k=rng.randrange(1, 18)))
            words.add(prefix + rng.choice(choices))
    return sorted(words)


def italian_forms(stress):
    words = set("""città cittá università qualità velocemente caffè ragazzi ragazze
        MANGIANDOGLIELO QUADRI CITTÀ I U Io Uva parlandone andarci vederla finirglielo
        dandolo paghi laghi giochi spiagge aiuola aiuole reliquie quaglia quaglie acqua
        crediamo credYamo credIamo mangiamo parlerebbero organizzazioni velocità
        áéíóú àèìòù ÁÉÍÓÚ é 猫𐐀città""".split())
    suffixes = """anza anze ico ice ici ica iche ichi ismo ismi abile abili ibile ibili ista iste isti istà istè
        istì oso osi osa ose mente atrice atrici ante anti azione azioni atore atori logia logie
        uzione uzioni usione usioni enza enze amento amenti imento imenti amente ità ivo ivi iva
        ive ammo ando ano are arono asse assero assi assimo ata ate ati ato ava avamo avano
        avate avi avo ar emmo endo ere erono essero ete eva evamo evano evate evi evo enda ende
        endi erà erai eranno erebbe erebbero erei eremmo eremo ereste eresti erete erò immo ire
        irono issero ita ite iti ito iva ivamo ivano ivate ivi ivo irà irai iranno
        irebbe irebbero irei iremmo iremo ireste iresti irete irò ir isca iscano isce isci isco
        iscono ono uta ute uti uto iamo Yamo iate aste asti este esti esse essi essimo isse issi
        issimo er Iamo abilità icità ività icativo icativa icazione icatore
        ativamente ivamente osamente icamente abilamente adamente a e i o u à è ì ò ù ch
        gh chi ghi""".split()
    pronouns = """ci gli la le li lo mi ne si ti vi sene gliela gliele glieli glielo gliene mela mele meli
        melo mene tela tele teli telo tene cela cele celi celo cene vela vele veli velo vene
        sela selo""".split()
    suffixes.extend(v + p for v in "ando endo ar er ir are ire".split() for p in pronouns)
    roots = [""] + """a ab abc abb baa aab aei qu qua aiu aiui aiai aiua uai uiu aaia
        g gh gioch pag cant mang fin parl gener cantab generat generic educ 𐐀 猫a a猫
        á áéìòù Ù ñ á I U IU aUa qU""".split()
    words.update(r + s for r in roots for s in suffixes)
    for letters in itertools.product("abiuqéU猫", repeat=4):
        prefix = "".join(letters)
        words.update(prefix + s for s in ("", "i", "ia", "ua", "ghi", "amenti", "amente", "iamo", "arlo"))
    if stress:
        rng = random.Random(4651)
        alphabet = "aeiouiuáéíóúàèìòùbcdfghlmnpqrstvzÁÈIUY猫𐐀́"
        choices = suffixes + [""] * 150
        for _ in range(60_000):
            words.add("".join(rng.choices(alphabet, k=rng.randrange(1, 21))) + rng.choice(choices))
    return sorted(words)


def forms(language):
    if language == "English":
        examples = """Yay Yboy YyY Yby skis skies dying lying tying idly gently ugly early
            only singly sky news howe atlas cosmos bias andes innings outings cannings
            herrings earrings proceeds exceeds succeeds running feeding agreeing hoping
            filing boxing relational conditional triplicate sensitiveness talkative
            vietnamization adoption replacement generously communism arsenal herring's
            dog's dogs' pony's dogs’ 'twas 'dog's' 's isn't can't easily hopping café
            cafés naïvely a猫s 猫ies 猫猫ies 🐈oping 🐈 🐈s inning canning exceeding succeeded
            generational 'fox's' “flying” résumé 𐐀s RUNNING PROCEED""".split()
        bases = """a b y yy yyy ay eye bye toy say dry cr play boy pray sky tie ski spring
            hike hopp feed rain run sit roll be hop fit hope bare rob test commun gener
            arsen proceed outing herring sing bat box new arrest win agree jog jump low
            bash class kiss red fast slow educat beauti operate strength condition
            relation horribl develop analog naïv caf café 猫 a猫 aa li bee cat cry bow by
            ties oak filing mess mix short fox yyyy joy fee gas odd hit ab abac alarm
            relate general arse adopt format probate control repeat borrow careful lucid
            cease visit apple pad organ argue happy merry élève 猫猫 🐈o""".split()
        endings = """s ss us ies ied es sses ed edly eed eedly ing ingly y ly izer izers
            ization ational tional enci anci abli entli ation ator alism aliti alli
            fulness ousli ousness iveness iviti biliti bli ogi li fulli lessli icate ative
            alize iciti ical ful ness al ance ence er ic able ible ant ement ment ent ism
            ate iti ous ive ize ion tion sion e ll ' 's 's' ings""".split()
    else:
        examples = """chevaux bateaux heureusement finissements finissions finissent
            commençaient collections nations mangeraient chantent payer quitter parler
            coller taper chats études garçons créées belles soleils près élèves été où œ
            œufs cœurs françaises orages pays aiguë ambiguë contiguës aigües ambiguïtés
            naïve maïs héroïque coïncidence tranquillement travailleuses constitueraient
            générosités rapidement chevaux-là l'été l'oiseau aujourd’hui á 猫𐐀chats
            riches intelligemment commencèrent feuilles manger éléphants ambiguës aiguës
            contiguë aiguilles création YEUx IYU HÉRITAGES payées""".split()
        bases = """a e é à y eu ay ai ei ou oi qui qu agu gu aigu ambigu i yé yy oeil par
            col tap parl coll chant mang fin nourr pay jet lav aim quitt pass espér cri
            arrêt garçon commenc commenç sol franç activ reli organis national éduca
            heureus généros abond tourna établiss fleur traduis longue étriqu constitution
            œuvr élèv cré créat douc heure chauss maqu cing 猫 a猫 o u au boy essay essai
            voy joy jou cueill croy trouv contigu fatigu long mange dorm dans étudi
            français cheva cheval rapid agi ag vast form formalis éduc scientif nation
            continu influent soleil appel envell net maison échapp forêt été très près
            règlement plais irma foyer supplé sai aïe àé""".split()
        endings = """s x e é ée és ées es i ie ies is it ît ir ira iras irai irais irait
            irent iriez irons iront irions irez iraient issant issants issantes issante
            ise issiez issions isses isse issa issais issait issaient issent îmes îtes er
            era eras erai erais erait eraient erions eriez erez erons eront èrent iez ez a
            ai as ât âmes âtes ait ais aient ant ants ante antes asse asses assiez assions
            ion ions ation ations ateur ateurs atrice atrices logie logies usion usions
            ution utions ence ences ement ements amment emment ment ments euse euses eux
            eaux aux issement issements ique iques ance ances able ables iste istes isme
            ismes if ifs ive ives ité ités ien ier ière ières iers èr enn onn ett ell eill
            guë ë assent""".split()
    words = set(examples) | set(bases) | {base + suffix for base in bases for suffix in endings}
    return sorted(words)


def stress_forms(language, rng):
    """Include overlapping glide marks and stems adjacent to suffix boundaries."""
    alphabet = "abouyYé'" if language == "English" else "éaëouyiqu"
    suffixes = ("", "s", "tion", "e", "ys", "ed", "sion", "ing", "ly", "ies", "y",
                "ent", "ive", "isme", "ement", "aux", "ées", "er", "issement",
                "èrent", "yions", "aient", "uez", "euses", "ë")
    words = {"".join(p) + s for p in itertools.product(alphabet, repeat=3) for s in suffixes}
    for _ in range(56_000):
        words.add("".join(rng.choices(alphabet + "brtpnçœïèæx", k=rng.randrange(1, 21))))
    return sorted(words)


def request(th, command, **data):
    return json.loads(subprocess.check_output(
        [th, command], input=json.dumps(data, ensure_ascii=False).encode(), timeout=30))


def compare(th, binding, language, words, lowercase, name):
    builder = binding.TextAnalyzerBuilder(binding.Tokenizer.whitespace())
    if lowercase:
        builder = builder.filter(binding.Filter.lowercase())
    reference = builder.filter(binding.Filter.stemmer(language)).build()
    config = dict(kind="whitespace", lowercase=lowercase,
                  language=LANGUAGES[language] + "_snowball")
    errors = 0
    for at in range(0, len(words), 8000):
        batch = words[at:at + 8000]
        text = " ".join(batch)
        expected = reference.analyze(text)
        tokens = request(th, "analyze-tokens", text=text, analyzer=dict(tokenizer=config))
        start = 0
        for i, (word, token, want) in enumerate(zip(batch, tokens, expected, strict=True)):
            end = start + len(word.encode())
            if (token["position"], token["start"], token["end"], token["position_length"]) != (i, start, end, 1):
                raise ValueError(f"{word!r}: wrong position or UTF-8 boundaries: {token}")
            if token["text"] != want:
                if errors < 20:
                    print(f"{word!r}: Tallyho {token['text']!r}, Tantivy {want!r}")
                errors += 1
            start = end + 1
    print(f"{language} {name} lowercase={lowercase}: {len(words)} stems, "
          f"{errors} mismatches", flush=True)
    return errors


def compare_stopwords(th, binding):
    # Check every preset against the union so a word unique to another
    # language will also exercise preservation, casing and token gaps.
    configs = {code: request(th, "with-stopwords", preset=code,
                             tokenizer=dict(kind="whitespace", lowercase=False))
               for code in STOPWORDS}
    words = sorted({word for config in configs.values() for word in config["stopwords"]})
    samples = [*words, *(word.upper() for word in words), "est", "été", "son", "Keep123"]
    text = " ".join(samples)
    for code, (language, size) in STOPWORDS.items():
        config = configs[code]
        stops = config["stopwords"]
        assert stops == sorted(set(stops)) and len(stops) == size, (code, len(stops))
        reference = binding.TextAnalyzerBuilder(binding.Tokenizer.whitespace()).filter(
            binding.Filter.stopword(language)).build()
        assert all(not reference.analyze(word) for word in stops), code
        tokens = request(th, "tokenize", text=text, tokenizer=config)
        assert [t["text"] for t in tokens] == reference.analyze(text), code
        excluded = set(stops)
        assert [t["position"] for t in tokens] == [i for i, w in enumerate(samples) if w not in excluded], code
    print(f"Stopwords: {len(configs)} presets, {sum(n for _, n in STOPWORDS.values())} entries, "
          f"{len(configs) * len(samples)} input positions", flush=True)


def compare_compounds(th, binding):
    cases = [
        ("", ["a"], []),
        ("a", ["a"], []),
        ("ABC ababc abcx", ["a", "ab", "bc", "c"], []),
        ("abc", ["c", "bc", "ab", "a"], []),
        ("Butterfly butterflyfly buttercupfly flybutter", ["fly", "butter"], []),
        ("猫é é猫 猫", ["猫", "é"], []),
        ("raincoat the coat raincoat", ["rain", "coat"], ["the", "coat"]),
    ]
    # Keep the original shared cases on the complete-split path too.
    shared = len(cases)
    cases += [
        ("abc ababc abcab ab", ["a", "ab", "bc"], []),
        ("abc abcabc ababc", ["ab", "a", "bc", "c", "abc"], []),
        ("abcde abcdex abcdeabcde", ["abcd", "abc", "ab", "cde", "de"], []),
        ("RAINCOAT Raincoat raincoat", ["Rain", "coat"], []),
        ("猫é猫 猫é 猫éé 猫猫é", ["猫", "猫é", "é猫"], []),
        ("K猫é É猫K", ["k", "猫", "é"], []),
    ]
    corpus = " ".join("".join(p) for n in range(1, 7) for p in itertools.product("ab猫", repeat=n))
    for dictionary in (["a", "ab", "b猫", "猫a"], ["猫", "猫a", "ab", "b", "a", "猫ab"]):
        cases.extend([(corpus, dictionary, []), (corpus, dictionary[::-1], [])])
    errors = 0
    for i, (text, words, stops) in enumerate(cases):
        builder = binding.TextAnalyzerBuilder(binding.Tokenizer.whitespace())
        builder = builder.filter(binding.Filter.lowercase())
        if stops:
            builder = builder.filter(binding.Filter.custom_stopword(stops))
        reference = builder.filter(binding.Filter.split_compound(words)).build()
        config = dict(kind="whitespace", lowercase=True, stopwords=stops)
        expected = reference.analyze(text)
        for greedy in ([False, True] if i < shared else [True]):
            analyzer = dict(tokenizer=config, compounds=words)
            if greedy:
                analyzer["tantivy_compounds"] = True
            output = request(th, "analyze-tokens", text=text, analyzer=analyzer)
            actual = [token["text"] for token in output]
            if actual != expected:
                j = next(j for j, pair in enumerate(itertools.zip_longest(actual, expected))
                         if pair[0] != pair[1])
                print(f"case {i} greedy={greedy} dictionary={words} token {j}: "
                      f"Tallyho {actual[j:j+5]!r}, Tantivy {expected[j:j+5]!r}")
                errors += 1
    print(f"Compound token text: {len(cases)} greedy, {shared} default, {errors} mismatches", flush=True)
    return errors


def compare_ordered_filters(th, binding):
    # The binding returns spellings only. Analyze individual words too so
    # repeated spellings and gaps have unambiguous original byte ranges.
    f = binding.Filter
    lower = ("Lowercase", f.lowercase())
    fold = ("AsciiFold", f.ascii_fold())
    alnum = ("AlphaNumOnly", f.alphanum_only())
    short = (dict(RemoveLong=dict(limit=4)), f.remove_long(4))
    stops = ["the", "cafe", "run"]
    stop = (dict(StopWords=dict(words=stops)), f.custom_stopword(stops))
    cases = [
        [lower, fold, stop, alnum, short],
        [stop, lower, fold, short, alnum],
        [short, fold, lower],
        [fold, short, lower],
        [alnum, fold],
        [fold, alnum],
        [lower, short],
        [short, lower],
    ]
    for language, code in LANGUAGES.items():
        stem = (dict(Stem=dict(language=code + "_snowball")), f.stemmer(language))
        cases.extend([[lower, stem, stop], [lower, stop, stem]])
    words = "THE the Café café Œ ßß éé 猫 猫猫 İx Ka a_b bad! １２３ abc abcd RUNNING run chevaux Häuser niños mangiandoglielo città".split()
    text = "  ".join(words)
    for stages in cases:
        builder = binding.TextAnalyzerBuilder(binding.Tokenizer.whitespace())
        for _, step in stages:
            builder = builder.filter(step)
        reference = builder.build()
        filters = [config for config, _ in stages]
        analyzer = dict(tokenizer=dict(kind="whitespace", lowercase=False), filters=filters)
        actual = request(th, "analyze-tokens", text=text, analyzer=analyzer)
        expected = []
        start = 0
        for position, word in enumerate(words):
            end = start + len(word.encode())
            for spelling in reference.analyze(word):
                expected.append(dict(text=spelling, start=start, end=end,
                                     position=position, position_length=1))
            start = end + 2
        assert [t["text"] for t in actual] == reference.analyze(text), (filters, actual, reference.analyze(text))
        assert actual == expected, (filters, actual, expected)
    print(f"Ordered filters: {len(cases)} chains, {len(words) * len(cases)} input positions", flush=True)


def check_phrase_aliases(th):
    # No Tantivy counterpart. Specify the original slices independently of
    # Tallyho's tokenizer, including punctuation and a dropped token.
    rules = [dict(words=["são", "paulo"], value="SP"),
             dict(words=["são", "paulo", "centro"], value="cidade"),
             dict(words=["sp", "sul"], value="recursive")]
    analyzer = dict(filters=["AsciiFold", dict(StopWords=dict(words=["de"]))],
                    phrase_synonyms=rules)
    text = "São–Paulo Centro de São Paulo Sul São de Paulo"
    expected = []
    data = text.encode()
    end = 0
    for spelling, position, source in [
        ("cidade", 0, "São–Paulo Centro"), ("sp", 2, "São Paulo"),
        ("sul", 3, "Sul"), ("sao", 4, "São"), ("paulo", 6, "Paulo"),
    ]:
        start = data.index(source.encode(), end)
        end = start + len(source.encode())
        expected.append(dict(text=spelling, start=start, end=end,
                             position=position, position_length=1))
    for order in (rules, rules[::-1]):
        analyzer["phrase_synonyms"] = order
        actual = request(th, "analyze-tokens", text=text, analyzer=analyzer)
        assert actual == expected, (actual, expected)
    print("Phrase aliases: longest match, gaps, non-recursion and UTF-8 spans in both rule orders", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("th")
    parser.add_argument("--binding", required=True, help="trusted site-packages directory")
    parser.add_argument("--stress", action="store_true", help="add seeded randomized words")
    parser.add_argument("--filters", action="store_true", help="also check compounds, stopwords, ordered filters and phrase aliases")
    args = parser.parse_args()
    sys.path.insert(0, args.binding)
    import tantivy

    if not tantivy.__version__.startswith("tantivy v0.26.2,"):
        raise ValueError(tantivy.__version__)
    failures = 0
    rng = random.Random(182)
    for lang in ("English", "French"):
        cases = [("generated", forms(lang))]
        if args.stress:
            cases.append(("stress", stress_forms(lang, rng)))
        for label, inputs in cases:
            for lower in (False, True):
                failures += compare(args.th, tantivy, lang, inputs, lower, label)
    for lang, generate in (("German", german_forms), ("Spanish", spanish_forms),
                           ("Italian", italian_forms)):
        words = generate(args.stress)
        for lower in (False, True):
            failures += compare(args.th, tantivy, lang, words, lower, "combined" if args.stress else "generated")
    if args.filters:
        compare_ordered_filters(args.th, tantivy)
        check_phrase_aliases(args.th)
        compare_stopwords(args.th, tantivy)
        failures += compare_compounds(args.th, tantivy)
    if failures:
        raise SystemExit(1)
