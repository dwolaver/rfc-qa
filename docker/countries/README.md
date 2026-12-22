# The list of the places served

IP Geolocation by DB-IP: <https://db-ip.com>

`served-ranges.txt.gz` holds the IPv4 and IPv6 address ranges that DB-IP's IP to Country Lite
database places in the United States (`US`) and Canada (`CA`). US territories, such as Puerto Rico
and Guam, have codes of their own and aren't included. The server answers questions only for
visitors whose address is in these ranges when it runs with `--region-list`, which the image's
`RFC_QA_PUBLIC=1` sets. [Visitor guards](../../docs/api.md#visitor-guards) describes the check.

The list is built from DB-IP's database of **December 2026** (`dbip-country-lite-2026-12.csv.gz`).
DB-IP.com licenses that database under the
[Creative Commons Attribution 4.0 International licence](https://creativecommons.org/licenses/by/4.0/),
and so is this list. It was changed: only the ranges placed in the two countries are kept, and
ranges next to each other are merged. The page links to DB-IP as the licence asks, and the image
carries the same credit in `/usr/share/licenses/rfc-qa/dbip/NOTICE`.

## The format

Gzipped UTF-8 text. The first line names the source, its month, its licence and the countries.
Each other line is one range, `first-last`, both addresses of one family. Each family's ranges are
in ascending order, without overlaps, IPv4 first. `scripts/build_country_list.py` writes it
deterministically, so the same database and countries give the same bytes.

## Refreshing it

DB-IP publishes the Lite database monthly. The list changes only when the owner chooses to
refresh it:

1. Download the month's IP to Country Lite CSV from
   <https://db-ip.com/db/download/ip-to-country-lite>, agreeing to its licence terms. Its file is
   named `dbip-country-lite-YYYY-MM.csv.gz`. Check it against the MD5 or SHA-1 the page gives,
   which are of the unzipped CSV: `zcat dbip-country-lite-YYYY-MM.csv.gz | sha1sum`.
2. Build the list from the repository's root:

   ```
   python -m scripts.build_country_list dbip-country-lite-YYYY-MM.csv.gz docker/countries/served-ranges.txt.gz --countries US,CA
   ```

   The month comes from the file's name, or from `--month YYYY-MM` when the file has been renamed.
3. Update the month above, and commit both files. The next image build ships them.

To serve another place, add its code to `--countries`, and update the server's message for
`REGION_NOT_SERVED`, which names the places served, with the docs that quote it.
