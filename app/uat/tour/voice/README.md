# The product tour's voice clips

These are the product tour's narration: one Ogg Opus clip for each line of
[`../narration.json`](../narration.json) (each caption, and the closing card's line), in English
(`en/`) and in Urdu (`ur/`), listed with their measurements in `manifest.json`. `make tour-voice`
makes them with Google Cloud Text-to-Speech, in the voices `tool/uat/tour_voice.py` names, and
`make tour` mixes them into the tour's narrated videos and its App Store preview's
([`docs/uat.md`](../../../../docs/uat.md#narration)).

**They are not under the MIT licence.** The repository's [`LICENSE`](../../../../LICENSE) does not
cover the 22 clips in `en/` and `ur/` (D-28 in
[`.planning/PROJECT.md`](../../../../.planning/PROJECT.md), decided by the owner on
13 December 2026). This repository gives no licence for them, and they may not be used to train or
improve speech models. They are committed so that CI, and anyone running `make tour`, can rebuild
the narrated tour without a Google Cloud key.

Google Cloud's [service terms](https://cloud.google.com/terms/service-terms), read only in part on
13 December 2026, say that the customer will not use output from an AI/ML Service, or allow its End
Users to, to create or improve models similar to a Google Model (section 17(b)). Whether
Text-to-Speech is such a service was not confirmed
([`THIRD_PARTY_NOTICES.md`](../../../../THIRD_PARTY_NOTICES.md#the-product-tours-voice)).
