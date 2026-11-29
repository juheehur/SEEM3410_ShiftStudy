# Speaker script: Same Hours, Different Shifts

Split: HUR Juhee presents slides 1–4 and 10–12; CHEN Lap To presents slides 5–9 (about five minutes each). Slides 13–19 are the appendix, used only for questions.

## Slide 1: Same Hours, Different Shifts

**HUR Juhee · about 0:20**

Split: Juhee presents slides 1–4 and 10–12; Lap To presents slides 5–9. About five minutes each, two hand-overs.

Good morning, everyone. I’m Juhee, and this is Lap To. Our project looks at a real service system: the creative-review desk at Manjeso, the webtoon advertising company I run. Our question is simple. With the same staff and the same paid hours, can better shifts cut how long creators wait for a decision?

## Slide 2: Moving one reviewer to Wednesday–Sunday is the best use of the same 90 paid hours

**HUR Juhee · about 0:45**

Here is the answer up front. First, demand arrives off shift: more than half of all uploads come in outside our Monday-to-Friday office hours, and the weekend ones simply wait until Monday. Second, the desk is not short of capacity. Our reviewers use under half of their paid hours, so a third weekday reviewer barely helps. Third, moving one reviewer to a Wednesday-to-Sunday rota lifts the share of uploads decided within 48 hours from 78.5 to 82 percent, at no extra cost. And fourth, hiring only pays off once volume grows by about half. The rest of the talk shows how we got there.

## Slide 3: Each upload waits for Manjeso, the advertiser, or both

**HUR Juhee · about 0:45**

Let me explain how the desk works, because it is not a simple queue. When a creator uploads a script, a sketch or the final artwork, my team and the advertiser are notified at the same time. Since September we use a single-approval rule. For scripts and sketches, whoever decides first settles the stage, so if the advertiser approves first, we skip the review. Finals need both sides. What I can control is when my two reviewers work and how often they check the queue. Headcount, paid hours and the advertisers’ behaviour are fixed. Our main measure is the share of uploads decided within 48 hours, because that is what creators feel.

## Slide 4: Half of all uploads arrive when no reviewer is on shift

**HUR Juhee · about 0:45, then hand over to Lap To**

And here is the problem. The blue line is uploads per hour on a weekday, the grey line on a weekend, and the shaded band is when we officially review. Creators work in the afternoon and late at night, so 53 percent of uploads arrive outside our hours, and 15 percent arrive at weekends. Volume also swings from about 40 to almost 190 a week as campaigns come in waves. As the operator, I see this every Monday morning: a pile of uploads left over from the weekend. Lap To will now show how we turned this into a simulation model.

## Slide 5: The model is built from 987 uploads in the current approval regime

**CHEN Lap To · about 0:55**

Thanks, Juhee. We worked from Manjeso’s production database: record-level data from July to the end of November. We modelled only the period after the single-approval rule started on 23 September, which gives 987 uploads. Uploads arrive in batches, so batch starts follow a Poisson process by weekday and hour, and we resample whole weeks because volume varies far more than Poisson allows. The advertiser’s delay depends strongly on when the upload arrives: about six hours in office time and almost two days at the weekend, so we resample it by time bucket. Review time uses the company’s figure of 35 minutes per upload. Holds are the one input we had to calibrate. We deleted no rows; we only excluded time stamps that come from late bulk confirmations or obvious mis-clicks.

## Slide 6: An event-scheduling model of reviewer sittings, holds and advertiser decisions

**CHEN Lap To · about 1:00**

The simulation is an event-scheduling model written in Python, driven by these seven events. An upload arrives and joins Manjeso’s queue. If the advertiser decides a script or sketch first, it leaves the queue. Reviewers come on and off shift, and while on shift they hold sittings in which they work through the queue in order; uploads on hold wait for a later sitting. Informal evening and weekend checks are included because they really happen. Each run has a two-week warm-up, 26 measured weeks and four extra weeks so that every upload is finished. We run 30 replications, and every policy sees exactly the same random uploads, using common random numbers, so the differences between policies are not noise. A small hand trace checks every event before any experiment runs.

## Slide 7: Tested on data it was not fitted to, the model is slightly conservative

**CHEN Lap To · about 1:00**

Is the model believable? We calibrated only the behaviour we cannot observe, how often reviewers return to the queue and how many uploads are put on hold, against the distribution of decision times. Then we compared the model with numbers it was never fitted to. For scripts and sketches, 83.5 percent are decided within 48 hours in reality and 81.4 percent in the model, and who decides first matches within about a point. So the model is slightly conservative. One gap we want to be open about: in reality a quarter of decisions happen on weekday evenings, when staff catch up in busy weeks, and the model has far fewer. Please treat the evening-shift results with more caution. The company’s own hold estimate made the model too fast, so we kept it as a sensitivity case.

## Slide 8: Five same-hours rotas were tested against hiring a third reviewer

**CHEN Lap To · about 0:50**

We then designed the policies to test one idea at a time. Five rotas keep the same two people and the same 90 paid hours, and one reference adds a third reviewer. Reviewer A always works Monday to Friday. P1 moves reviewer B to a late weekday shift, which tests evening cover. P2 and P3 move B to Tuesday–Saturday and Wednesday–Sunday, which test weekend cover. P4 is Wednesday–Sunday starting at one o’clock, combining both. P5 keeps today’s hours but has both reviewers check the queue every hour, which tests whether checking more often is enough. The reference costs 45 more paid hours a week and tells us what hiring would buy.

## Slide 9: Wednesday–Sunday cover lifts the 48-hour rate by 3.5 points at no extra cost

**CHEN Lap To · about 1:10, then hand back to Juhee**

Here are the results. The bars show the change in the share of uploads decided within 48 hours, compared with today. Moving reviewer B to Wednesday–Sunday adds 3.5 points, from 78.5 to 82 percent, and the confidence interval is only plus or minus 0.2. Starting B’s day later gives the same. Tuesday–Saturday gets about three-quarters of the gain because it covers only Saturday. A late weekday shift adds 0.6, and checking more often adds nothing. The third reviewer adds just 0.3 points for 50 percent more paid hours. Finals gain the most, about 4.6 points, because a final always needs our confirmation. On the right, P3 also lifts the 24-hour rate by five points, cuts the 90th-percentile wait by about nine hours and brings the Monday backlog from 28 to 17 uploads. Juhee will explain why this happens and what it means for the business.

## Slide 10: Waiting comes from weekends, not from weekday capacity

**HUR Juhee · about 0:40**

Thank you, Lap To. Why does a schedule change beat a new hire? Three facts. Our reviewers use only 46 percent of their paid hours, so weekday capacity is not the bottleneck, which is why a third weekday reviewer adds only 0.3 points. The waiting comes from the weekend: with B working Saturday and Sunday, the Monday-morning pile falls from 28 to 17. For me as the owner, the lesson is to move the hours we already pay for before adding headcount.

## Slide 11: Wednesday–Sunday stays ahead of hiring until volume passes 1.5 times today’s

**HUR Juhee · about 0:50**

We also checked what happens if our assumptions are wrong. The table changes one input at a time: more volume, slower reviews, the company’s own hold estimate, no informal checks, and slower advertisers. At today’s volume, the Wednesday–Sunday rota stays the best same-hours option in every case, and without informal checks its gain grows to five points. The ranking flips only when demand outgrows two people: at double volume, a third reviewer wins. On the right, at 35 minutes per upload, the switch comes between 1.5 and 1.75 times today’s volume, about 160 to 185 uploads a week. Our three busiest weeks were already close to that, so this is the number I will watch.

## Slide 12: Move reviewer B to Wednesday–Sunday now; add a reviewer when weekly uploads stay above about 160

**HUR Juhee · about 0:55**

So, our recommendation. Now: move reviewer B to Wednesday to Sunday and keep A on Monday to Friday. It costs no extra paid hours and lifts the 48-hour rate from 78.5 to 82 percent. The trade-off is weekend work for one person and a single reviewer on Mondays and Tuesdays. Later: when the four-week average passes about 160 uploads a week, add a third reviewer and keep the weekend cover. As a next step, I plan to pilot the rota for one month and log when each review starts, which will replace our two biggest assumptions with real data. Thank you, and we are happy to take questions. Lap To will take questions on the model, and I will take questions on the business.

## Slide 13: Appendix: backup for questions

**Backup, not presented. If asked: Lap To answers questions on inputs, calibration, results and data cleaning (A1–A3, A5). Juhee answers questions on when to hire and on the business assumptions (A4, A6).**



## Slide 14: Input distributions were chosen from the data, not assumed

**Backup · Lap To. Why bucketed advertiser delays: the median ranges from 6 to 44 hours depending on upload time, and the KS tests reject a common distribution. Why Gamma: lowest AIC of four families, with Weibull almost tied. The mean is scaled to the company’s 35 minutes because the gap between two clicks is not the whole review.**



## Slide 15: Calibration fits the median well but not every tail

**Backup · Lap To. The fit is close around the median, but the model’s script and sketch tail is longer than observed and the final tail is shorter. The validation on slide 7 matters more: the creator-facing 48-hour and 24-hour rates are within 2 to 4 points. The best gap sits at the smallest value tried, which means that with 35-minute reviews the reviewers effectively work the queue all shift.**



## Slide 16: Results for every policy

**Backup · Lap To. P3 and P4 tie on the 48-hour rate. We recommend P3 because it keeps reviewer B on normal office hours; P4 clears slightly more of the Monday backlog but asks for evening work as well as weekends. Finals gain more than scripts and sketches because a final needs Manjeso’s confirmation, so weekend cover helps it directly.**



## Slide 17: A third reviewer wins only when review effort and volume are both high

**Backup · Juhee. Read across a row: once the number turns positive, hiring beats the rota. At the company’s 35 minutes per upload that happens between 1.5 and 1.75 times today’s volume. If reviews really take closer to 52 minutes, the switch comes almost immediately, so measuring review time during the pilot matters.**



## Slide 18: No rows were deleted; timing samples leave out recording artefacts

**Backup · Lap To. Cleaning never deletes a row: each rule only marks which time stamps can be used as review times. The outcome of a decision, approve or revise, is kept even when its time stamp is not usable.**



## Slide 19: Most assumptions were tested; two cannot be checked with today’s data

**Backup · Juhee. The two things the data cannot settle are the evening catch-up and weekend pay. Both matter for the business case, which is why the next step is a one-month pilot rather than a permanent change.**


