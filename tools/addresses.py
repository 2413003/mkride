"""Makes assets/addresses.txt: every street, school and station in Milton Keynes, for the booking form's suggestions.

    pip install pyshp shapely scipy
    python3 tools/addresses.py [folder to keep the downloads in]

It downloads about 3.2 GB of free national lists, keeps the Milton Keynes part and joins them up:
  Ordnance Survey   Open Names (streets, stations), Open Roads (where streets run), Open Linked Identifiers (address to street)
  ONS               UPRN Lookup (address to postcode)
  Dept of Education Get Information About Schools
  Companies House   which estate people say each street is in, and which postcode some house numbers have
Run it again two or three times a year, so that new streets are included.
"""
import collections, csv, datetime, io, json, os, re, subprocess, sys, zipfile
import shapefile
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

KEEP = sys.argv[1] if len(sys.argv) > 1 else 'address-data'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'addresses.txt')
COUNCIL = 'E06000042'                      # Milton Keynes, in the ONS list
AREA = (474000, 224000, 500000, 262000)    # a box round it, in metres on the national grid
OS = 'https://api.os.uk/downloads/v1/products/'

# Estates that Ordnance Survey's list leaves out
MORE = ['Brooklands', 'Broughton Gate', 'Fairfields', 'Oakridge Park', 'Eagle Farm', 'Galley Hill', 'Lakes Estate', 'Oakgrove', 'Bleak Hall',
        'Mount Farm', 'Magna Park', 'Denbigh Hall', 'Loughton Lodge', 'Granby', 'Kents Hill Park', 'Pineham', 'Snelshall East', 'Snelshall West']
# Other spellings, and small areas that people know by a bigger name
SAME = {'old farm': 'Old Farm Park', 'cmk': 'Central Milton Keynes', 'fairfield': 'Fairfields', 'brookland': 'Brooklands', 'knowhill': 'Knowlhill',
        'knowl hill': 'Knowlhill', 'white house': 'Whitehouse', 'whitehouse park': 'Whitehouse', 'crown hill': 'Crownhill', 'stoney stratford': 'Stony Stratford',
        'brownswood': 'Browns Wood', 'sherrington': 'Sherington', 'caldercotte': 'Caldecotte', 'west denbigh': 'Denbigh West', 'furzton lake': 'Furzton',
        'old bletchley': 'Bletchley', 'far bletchley': 'Bletchley', 'west bletchley': 'Bletchley', 'poets estate': 'Newport Pagnell', 'green park': 'Newport Pagnell',
        'long street': 'Hanslope', 'tathall end': 'Hanslope', 'church end': 'Hanslope', 'new haversham': 'Haversham', 'old haversham': 'Haversham',
        'hurst end': 'North Crawley', 'petsoe end': 'Emberton', 'willen park': 'Willen', 'willen lake': 'Willen', 'the bowl': 'Furzton', 'calverton end': 'Fairfields',
        'brook furlong': 'Broughton', 'bleak hill': 'Bleak Hall', 'eagle farm south': 'Eagle Farm', 'bancroft park': 'Bancroft',
        'wolverton mill east': 'Wolverton Mill', 'wolverton mill south': 'Wolverton Mill'}
# Streets with few homes, whose neighbours give the wrong estate
RIGHT = {'Livingstone Drive': 'Newlands', 'Rainbow Drive': 'Leadenhall', 'Marlborough Gate': 'Central Milton Keynes'}
# Well-known places that none of the lists has, written like the lines of the file
KNOWN = """centre:mk|Central Milton Keynes|
Midsummer Place|Central Milton Keynes|9 3GB
Xscape|Central Milton Keynes|9 3XS
Milton Keynes Theatre|Central Milton Keynes|9 3NZ
MK Gallery|Central Milton Keynes|9 3QA
Unity Place|Central Milton Keynes|9 1UP
Campbell Park|Central Milton Keynes|
Planet Ice|Central Milton Keynes|
Stadium MK|Bletchley|1 1ST
IKEA|Bletchley|1 1QB
Bletchley Park|Bletchley|3 6EB
Bletchley Leisure Centre|Bletchley|2 2HQ
Willen Lake|Willen|15 0DS
Furzton Lake|Furzton|
Caldecotte Lake|Caldecotte|
Gulliver's Land|Newlands|15 0DT
National Badminton Centre|Loughton Lodge|8 9LA
Shenley Leisure Centre|Shenley Church End|5 6HF
Stantonbury Leisure Centre|Stantonbury|14 6BN
Woughton Leisure Centre|Leadenhall|6 5EJ
Oakgrove Leisure Centre|Middleton|10 9JQ
Middleton Pool|Newport Pagnell|
Wolverton Swimming and Fitness Centre|Wolverton|12 5GH
Milton Keynes Museum|Wolverton|12 5EL
Kingston Centre|Kingston|
Westcroft District Centre|Westcroft|4 4DD
E-Act Ousedale School, Olney Campus|Olney|"""
SHORT = {'rd': 'road', 'st': 'street', 'ave': 'avenue', 'av': 'avenue', 'cl': 'close', 'dr': 'drive', 'ln': 'lane', 'ct': 'court', 'pl': 'place',
         'blvd': 'boulevard', 'gdns': 'gardens', 'cres': 'crescent'}


def download(url, name):
    path = os.path.join(KEEP, name)
    if not os.path.exists(path):
        print('downloading', name)
        subprocess.run(['curl', '-sSfL', '--retry', '3', '-o', path + '.part', url], check=True)
        os.rename(path + '.part', path)
    return path


def lines(path, wanted):
    """The rows of the first file in a zip whose name matches."""
    z = zipfile.ZipFile(path)
    inside = next(n for n in z.namelist() if re.search(wanted, n))
    return csv.reader(io.TextIOWrapper(z.open(inside), 'utf-8-sig', errors='replace'))


def plain(text):
    return re.sub(r' +', ' ', re.sub(r'[^a-z0-9 ]', '', text.lower().replace('&', ' and ').replace('-', ' '))).strip()


os.makedirs(KEEP, exist_ok=True)
curl = lambda url: subprocess.run(['curl', '-sSf', url], capture_output=True, text=True, check=True).stdout

# ---------- Ordnance Survey: names of streets and places, and where the streets run
names = zipfile.ZipFile(download(OS + 'OpenNames/downloads?area=GB&format=CSV&redirect', 'opname.zip'))
rows = [r for n in names.namelist() if re.search(r'/SP\d\d\.csv$', n, re.I)
        for r in csv.reader(io.TextIOWrapper(names.open(n), 'utf-8-sig')) if 'Milton Keynes' in (r[18], r[21], r[24])]
street = {r[0]: r for r in rows if r[7] in ('Named Road', 'Section Of Named Road')}
estates = {plain(n): n for n in MORE + [r[2] for r in rows if r[6] == 'populatedPlace' and r[7] != 'City']}
estates.update(SAME)
folded = lambda n: estates.get(plain(n), n)

roads = zipfile.ZipFile(download(OS + 'OpenRoads/downloads?area=GB&format=ESRI%C2%AE%20Shapefile&redirect', 'roads.zip'))
part = lambda e: io.BytesIO(roads.read(next(n for n in roads.namelist() if n.endswith('SP_RoadLink.' + e))))
shapes = shapefile.Reader(shp=part('shp'), dbf=part('dbf'), shx=part('shx'))
field = [f[0] for f in shapes.fields[1:]].index('nameTOID')
runs_along = collections.defaultdict(list)
for s in shapes.iterShapeRecords(bbox=AREA):
    if s.record[field] in street and len(s.shape.points) > 1:
        runs_along[s.record[field]].append(LineString([p[:2] for p in s.shape.points]))
runs_along = {k: unary_union(v) for k, v in runs_along.items()}

# ---------- Every address point: its postcode (ONS) and its street (Ordnance Survey)
found = json.loads(curl('https://www.arcgis.com/sharing/rest/search?q=title%3A%22National%20Statistics%20UPRN%20Lookup%22&sortField=modified&sortOrder=desc&num=20&f=json'))
newest = next(r['id'] for r in sorted(found['results'], key=lambda r: -r['created']) if 'User Guide' not in r['title'])
where = {}
for r in lines(download(f'https://www.arcgis.com/sharing/rest/content/items/{newest}/data', 'nsul.zip'), r'_SE\.csv$'):
    if COUNCIL in r:
        where[r[0]] = (float(r[1]), float(r[2]), r[3].strip())
links = {f['fileName'].split('csv_')[1].rsplit('-', 1)[0]: f['url'] for f in json.loads(curl(OS + 'LIDS/downloads'))}
usrns = collections.defaultdict(set)
for r in lines(download(links['BLPU-UPRN-Street-USRN'], 'uprnusrn.zip'), r'USRN_\d+\.csv$'):
    if r[1] in where:
        usrns[r[1]].add(r[4])
wanted = set().union(*usrns.values())
named = collections.defaultdict(set)
for r in lines(download(links['Road-TOID-Street-USRN'], 'roadusrn.zip'), r'USRN_\d+\.csv$'):
    if r[4] in wanted and r[1] in street:
        named[r[4]].add(r[1])

on = collections.defaultdict(list)         # street: its address points
for u, (x, y, code) in where.items():
    choice = {t for n in usrns.get(u, ()) for t in named.get(n, ())}
    if not choice or not re.fullmatch(r'MK\d{1,2} \d[A-Z]{2}', code):
        continue
    away, t = min((runs_along[t].distance(Point(x, y)) if t in runs_along else 60, t) for t in choice)
    if away <= 300:
        on[t].append((x, y, code))
middle = {t: (sum(a[0] for a in v) / len(v), sum(a[1] for a in v) / len(v)) for t, v in on.items()}

# ---------- Companies House: the estate people give for a street, and the postcode of some house numbers
uses = collections.defaultdict(set)
for t, v in on.items():
    for a in v:
        uses[a[2]].add(t)
page = curl('https://download.companieshouse.gov.uk/en_output.html')
latest = re.search(r'BasicCompanyDataAsOneFile-[\d-]+\.zip', page).group()
says, number = collections.defaultdict(collections.Counter), collections.defaultdict(lambda: collections.defaultdict(set))
for r in lines(download('https://download.companieshouse.gov.uk/' + latest, 'companies.zip'), r'\.csv$'):
    code = r[9].strip() if len(r) > 9 else ''
    if code not in uses:
        continue
    given = plain(' '.join(r[4:8]))
    full = ' '.join(SHORT.get(w, w) for w in given.split())
    for t in uses[code]:
        look = re.compile(r'(?:^| )(?:(\d+)[a-z]? )?' + re.escape(plain(street[t][2])) + r'(?: |$)')
        text = full if look.search(full) else given
        m = look.search(text)
        if not m:
            continue
        if m.group(1):
            number[t][int(m.group(1))].add(code)
        hit = [e for e in estates if re.search(r'(?:^| )' + e + r'(?: |$)', text[m.end():])]
        if hit:
            says[t][estates[max(hit, key=len)]] += 1

# ---------- The estate of each street: what people say, or else what they say about the streets around it
sure = {t: v.most_common(1)[0][0] for t, v in says.items() if sum(v.values()) > 1 and v.most_common(1)[0][1] >= .6 * sum(v.values())}
order = list(sure)
tree = cKDTree([middle[t] for t in order])


def around(xy, t=None):
    votes = collections.Counter()
    for d, i in zip(*tree.query(xy, k=9)):
        u, weight = order[i], 1 / (60 + d)
        if t:
            if {a[2][:-1] for a in on[t]} & {a[2][:-1] for a in on[u]}: weight *= 4
            if street[u][2] == street[t][2] and d < 900: weight *= 8
        votes[sure[u]] += weight
    return votes


estate = {}
for t in on:
    near, place = around(middle[t], t), folded(street[t][18])
    if street[t][2] in RIGHT: estate[t] = RIGHT[street[t][2]]
    elif t in sure: estate[t] = sure[t]
    elif place not in ('', 'Milton Keynes', 'Bletchley'): estate[t] = place
    else: estate[t] = next((e for e, _ in says[t].most_common() if e in near), near.most_common(1)[0][0])


# ---------- Write it out
def spans(codes):
    """{number: postcode} as {postcode: [(3, 11), (20, 20)]}, where 3 to 11 means every other number."""
    out = collections.defaultdict(list)
    for odd in (0, 1):
        k = [n for n in sorted(codes) if n % 2 == odd]
        i = 0
        while i < len(k):
            j = i
            while j + 1 < len(k) and codes[k[j + 1]] == codes[k[i]]: j += 1
            out[codes[k[i]]].append((k[i], k[j]))
            i = j + 1
    return out


def short(codes, numbers={}):
    by = collections.defaultdict(list)
    for c in sorted(codes):
        first, last = c[2:].split()
        s = ','.join(str(a) if a == b else f'{a}-{b}' for a, b in sorted(numbers.get(c, ())))
        by[first].append(last + (':' + s if s else ''))
    return '/'.join(k + ' ' + ' '.join(v) for k, v in sorted(by.items(), key=lambda i: int(i[0])))


joined = {}
for t, v in on.items():
    count, numbers = joined.setdefault((street[t][2], estate[t]), (collections.Counter(), collections.defaultdict(set)))
    count.update(a[2] for a in v)
    for n, c in number[t].items(): numbers[n] |= c
streets = []
for (n, e), (count, numbers) in joined.items():
    total = sum(count.values())
    codes = [c for c, k in count.items() if k > 1 or k > .04 * total or total < 12]
    one = {k: next(iter(c)) for k, c in numbers.items() if len(c) == 1 and c <= set(codes)}
    streets.append((-total, n, e, short(codes, spans(one) if len(codes) > 1 else {})))

by_name = collections.defaultdict(list)
for t in on: by_name[plain(street[t][2])].append(t)


def estate_of(r):
    """A school's estate: as its record says, or else that of its street, or else that of the addresses round it."""
    for part in ('Locality', 'Address3'):
        if plain(r[part]) in estates: return estates[plain(r[part])]
    if not r['Easting']: return ''
    xy = float(r['Easting']), float(r['Northing'])
    near = sorted((Point(xy).distance(Point(middle[t])), t) for t in by_name[re.sub(r'^[0-9 ]+', '', plain(r['Street']))])
    return estate[near[0][1]] if near and near[0][0] < 1500 else around(xy).most_common(1)[0][0]


places = {tuple(line.split('|')) for line in KNOWN.split('\n')}
day = datetime.date.today()
for back in range(7):
    try:
        d = (day - datetime.timedelta(days=back)).strftime('%Y%m%d')
        gias = download(f'https://ea-edubase-api-prod.azurewebsites.net/edubase/downloads/public/edubasealldata{d}.csv', 'schools.csv')
        break
    except subprocess.CalledProcessError:
        continue
for r in csv.DictReader(open(gias, encoding='cp1252')):
    if r['LA (name)'] == 'Milton Keynes' and r['EstablishmentStatus (name)'].startswith('Open') and r['TypeOfEstablishment (name)'] != 'Secure units':
        n = r['EstablishmentName'].strip()
        places.add((n.title() if n.isupper() and ' ' in n else n, estate_of(r), short([r['Postcode'].strip().upper()])))
have = {plain(p[0]) for p in places}
for r in rows:
    if r[7] in ('Railway Station', 'Bus Station', 'Coach Station', 'Hospital', 'Hospice', 'Higher or University Education') and r[2] != 'Eaglestone View':
        n = r[2] + (' station' if r[7] == 'Railway Station' else '')
        if plain(n) not in have:
            # a station's name already says where it is
            places.add((n, '' if 'Station' in r[7] else around((float(r[8]), float(r[9]))).most_common(1)[0][0], ''))

year = day.year
with open(OUT, 'w', encoding='utf-8') as f:
    f.write(f'''# Milton Keynes streets, schools and stations, for the suggestions on mkride.co.uk's booking form. Made by tools/addresses.py.
# Contains OS data © Crown copyright and database right {year}
# Contains Royal Mail data © Royal Mail copyright and database right {year}
# Contains National Statistics data © Crown copyright and database right {year}
# Contains public sector information licensed under the Open Government Licence v3.0
# https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/
#
# Street|estate|postcodes, busiest streets first. MK is left off the postcodes: "13 8DG:17" is MK13 8DG, which has number 17,
# and "3-11" is 3, 5, 7, 9 and 11. A line that starts with * is a school, station or other place.
''')
    for p in sorted(places): f.write('*' + '|'.join(p) + '\n')
    for s in sorted(streets): f.write('|'.join(s[1:]) + '\n')
print(len(places), 'places,', len(streets), 'streets,', os.path.getsize(OUT), 'bytes')
