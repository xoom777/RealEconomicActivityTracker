# X post v1 (2026-11-29)

Images, in order: `en_1_ulsan_before_after.png`, `en_2_pipeline.png`, `en_3_mistake.png`, `en_4_ulsan_data.png`

---

**Free satellite imagery caught a new factory going up in Ulsan, Korea.**

I built a tracker for real-world industrial activity using only public data: Busan port, Samsung's Pyeongtaek and Taylor fabs, and Ulsan's industrial complex, checked every month from orbit. No API keys, no GPU.

Here's why, how it works, what it found, and the mistakes that almost fooled me.

**Why**
Official production stats arrive a month late. Earnings arrive a quarter late. Satellites pass over the same spot every 5 days.

The goal is an independent, near-real-time read on physical activity: is the fab still expanding, is the port yard filling up, is a new plant actually being built? If it works, anyone can check capex and trade stories against the ground, for free, before the numbers come out.

**The stack**
ESA Sentinel-2 imagery (10m, every 5 days) streamed straight from AWS. Per-pixel cloud masking, then a monthly median composite. Inside fixed site boundaries I measure new roofs and paving, bare earth and built-up land, and compare each month with the same month in past years.

All the code was written by chatting with Claude Code.

**What it found**
In Ulsan, bright non-vegetated surface rose from 4.5% to 6.2% of the tracked area. 2026 beat 2023 in 8 of 8 comparable months. More than half of the new area is a single riverside lot that went from bare dirt to ~0.2 km² of new roofs, consistent with reports of Hyundai's new Ulsan EV plant.

The other sites are honest "not yet." Taylor's build-out is obvious to the eye, but simple thresholds read white roofs as bare ground. At Busan port, a bright pixel can mean an empty concrete yard or stacked containers.

**Mistake #1: AI thought factory roofs were containers**
I asked a segmentation model (SAM) to find "shipping containers" at Busan New Port. It also tagged the factory roofs behind the terminals. The detected area drifted year to year and produced a fake +8.7% "growth" signal.
Fix: lock the boundaries and compare the exact same ground every month.

**Mistake #2: I was tracking farmland**
My coordinates for Samsung's Taylor fab were off. For a while I was carefully analyzing fields 5km away 😅
Lesson: look at the picture before you trust the numbers.

**Mistake #3: the seasons lie**
Raw indices at the port swung 3x every year just from sun angle. Same-month comparisons only.

**Limits**
• 10m pixels measure surface change, not container counts or fab utilization
• Cloudy months are dropped
• Not yet validated against official stats, so too early to call it a leading indicator

Next: correlate with Busan port throughput and Korea's industrial production index.

Code (MIT): github.com/xoom777/RealEconomicActivityTracker
