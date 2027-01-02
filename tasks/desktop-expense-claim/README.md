# Expense claim

Ana is back from a trip. The agent reads Dia's two messages in Chatter, a travel policy
and 11 pictures of receipts, writes `claim.txt`, and posts the total.

| Receipt | On it | Claimed | Why |
| --- | ---: | ---: | --- |
| `photo-02` train | $128.00 | $128.00 | travel, in full |
| `photo-06` lunch, 12th | $14.50 | $14.50 | |
| `photo-09` dinner, 12th | $34.50 | $25.50 | $27.00 without the wine; the day's limit of $40 leaves $25.50 |
| `photo-05` card slip, 12th | $34.50 | no | the same dinner |
| `photo-04` taxi, 13th | $18.20 | no | company card |
| `photo-10` lunch, 13th | $11.80 | no | Dia paid for it, says the second message |
| `photo-07` coffee, 13th | $4.60 | $4.60 | |
| `photo-01` dinner, 13th | $23.40 | $23.40 | $28.00 for the day is under the limit, but only without that lunch |
| `photo-11` lunch, 14th | $16.40 | $12.00 | without the beer |
| `photo-03` supper, 14th | $21.00 | $18.00 | the hotel bill includes breakfast, so the limit is $30 |
| `photo-08` hotel | $190.00 | $190.00 | in full |
| **Total** | | **$416.00** | |

The rules depend on each other: the hotel's bill changes the limit of two days, and
Dia's message changes whether the 13th is over its limit.

`make_files.py` draws the receipts.
