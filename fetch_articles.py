import requests
from bs4 import BeautifulSoup
import json

urls = [
    'https://reddeeradvocate.com/2026/12/05/alberta-rcmp-major-crimes-unit-investigate-homicide-in-sylvan-lake/',
    'https://reddeeradvocate.com/2026/12/05/volt-hockey-comes-to-central-alberta/',
    'https://reddeeradvocate.com/2026/12/05/red-deers-unemployment-rate-falls-to-4-9-per-cent-in-november/',
    'https://calgarydispatch.com/article/alberta-makes-nurse-practitioner-primary-care-program-permanent',
    'https://alberta.ca/announcements.cfm?xID=9823536660D95-B471-9859-ECFA94B0493FD7A1',
    'https://medicinehatnews.com/news/local-news/2026/12/05/albertas-orders-in-council-foreign-land-exemptions-granted-municipal-annexations-approved-and-energy-deputy-appointed',
    'https://apnews.com/article/canada-climate-carney-miss-target-7bc733c2c8a9c164b88ea564fd0f3038',
    'https://www.cbc.ca/news/canada/calgary/university-of-calgary-review-calgary-water-system-9.7443826',
    'https://calgaryherald.com/news/city-council-grapples-with-calgary-transits-worsening-cost-recovery'
]

results = {}
for url in urls:
    try:
        r = requests.get(url, timeout=15, headers={'User-Agent': 'Mozilla/5.0'})
        soup = BeautifulSoup(r.text, 'html.parser')
        main = soup.find('main') or soup.find('article') or soup.find('div', class_='entry-content') or soup.find('div', class_='post-content')
        text = main.get_text()[:3000] if main else soup.get_text()[:3000]
        results[url] = text
    except Exception as e:
        results[url] = f'ERROR: {e}'

with open('/home/q/news-blast/article_texts.json', 'w') as f:
    json.dump(results, f, indent=2)

print("Done")