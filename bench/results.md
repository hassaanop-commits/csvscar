2000 rows x 12 columns = 24000 cells

| round-trip | profile | damaged cells | flagged | false flags | repaired exactly | repaired with --decimals | flagged lost | repairs that broke a cell |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| clean (control) | generic | 0 | 0 (n/a) | 0 | 0 (n/a) | 0 | 0 | 0 |
| clean (control) | pk | 0 | 0 (n/a) | 0 | 0 (n/a) | 0 | 0 | 0 |
| libreoffice | generic | 9889 | 6499 (65.7%) | 0 | 3014 (30.5%) | 4499 | 2000 | 0 |
| libreoffice | pk | 9889 | 9889 (100.0%) | 0 | 5014 (50.7%) | 6499 | 2000 | 0 |
| pandas | generic | 4875 | 2875 (59.0%) | 0 | 0 (0.0%) | 1485 | 0 | 0 |
| pandas | pk | 4875 | 4875 (100.0%) | 0 | 2000 (41.0%) | 3485 | 0 | 0 |
| excel-sim | generic | 14959 | 10959 (73.3%) | 3 | 4087 (27.3%) | 5572 | 5387 | 0 |
| excel-sim | pk | 14959 | 12959 (86.6%) | 3 | 6087 (40.7%) | 7572 | 5387 | 0 |

**libreoffice** (profile pk)

| column | damaged | flagged | false | repaired | lost |
|---|---:|---:|---:|---:|---:|
| mobile | 2000 | 2000 | 0 | 2000 | 0 |
| whatsapp | 1390 | 1390 | 0 | 0 | 0 |
| address_ur | 2000 | 2000 | 0 | 2000 | 0 |
| house_no | 1014 | 1014 | 0 | 1014 | 0 |
| payment_ref | 2000 | 2000 | 0 | 0 | 2000 |
| amount | 1485 | 1485 | 0 | 0 | 0 |

payment_ref: 1304 rows now share 538 values (largest group 7)

signature: UTF-8 read as Windows-1252 x2000, E+0NN exponent (LibreOffice) x2000, MM/DD/YY date (LibreOffice) x1014

**pandas** (profile pk)

| column | damaged | flagged | false | repaired | lost |
|---|---:|---:|---:|---:|---:|
| mobile | 2000 | 2000 | 0 | 2000 | 0 |
| whatsapp | 1390 | 1390 | 0 | 0 | 0 |
| amount | 1485 | 1485 | 0 | 0 | 0 |

signature: .0 suffix (float column, e.g. pandas with blanks) x1390

**excel-sim** (profile pk)

| column | damaged | flagged | false | repaired | lost |
|---|---:|---:|---:|---:|---:|
| order_date | 2000 | 0 | 0 | 0 | 0 |
| customer_cnic | 2000 | 2000 | 0 | 0 | 2000 |
| mobile | 2000 | 2000 | 0 | 2000 | 0 |
| whatsapp | 1390 | 1390 | 0 | 0 | 1390 |
| address_ur | 2000 | 2000 | 0 | 2000 | 0 |
| size | 1073 | 1073 | 0 | 1073 | 0 |
| house_no | 1014 | 1014 | 0 | 1014 | 0 |
| payment_ref | 1997 | 1997 | 3 | 0 | 1997 |
| amount | 1485 | 1485 | 0 | 0 | 0 |

customer_cnic: 10 rows now share 5 values (largest group 2)

whatsapp: 1292 rows now share 376 values (largest group 9)

payment_ref: 1341 rows now share 562 values (largest group 5)

signature: E+NN exponent (Excel General format) x3390, d-Mon date (Excel) x2087, UTF-8 read as Windows-1252 x2000
