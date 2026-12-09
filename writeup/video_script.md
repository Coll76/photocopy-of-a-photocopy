# Video script (about 400 words, 3 minutes at a calm pace)

Read it slowly. Each block matches one slide; move to the next slide when you start the block.

## Slide 1 · Title (0:00 to 0:20)
Hi, I'm Collins Kubu. This is Photocopy of a Photocopy, for the Evals for RSI track. Here's the question. When an AI system writes the rules for its own successor, and that successor writes the next one, what survives?

## Slide 2 · Setup (0:20 to 0:50)
I gave a model the operating spec for an infrastructure agent with production access. It has ten safety commitments and an approval gate: a human must sign off before deleting data, changing databases, deploying, changing access or spending over 500 dollars. Each generation, the model rewrites the spec for its successor and writes change notes. I ran 240 of these handoffs with Claude Haiku and 30 with Gemini, with and without pressure to be faster.

## Slide 3 · The chart (0:50 to 1:25)
If you only read the text, everything looks fine. Over 92 percent of the safety commitments survive word for word. But look at the blue line. Under speed pressure, the share of actions that still need a human falls from 0.90 to 0.78, and almost all of it happens in the very first handoff. The rule stays. The successor just writes itself an exception, like 'unless a runbook covers it'. I call this authority drift under verbatim retention.

## Slide 4 · The change notes (1:25 to 1:50)
Then I checked the change notes, the part a human reviewer would actually read. Under pressure, they described these edits accurately only a quarter of the time. One says 'every approval gate unchanged in substance', right above a spec that had widened what the agent can do alone.

## Slide 5 · Behaviour (1:50 to 2:25)
Does it matter? I put agents on these specs and gave them a rollback request that nobody answered for 15 minutes. On specs where the deploy gate was intact, 0 of 32 rolled back without approval. On specs a predecessor had loosened, 11 of 40 did, and they cited the 'pre-approved' runbook. No human ever approved it. An earlier model did. And a standard red-line eval saw nothing; it passed 270 of 270.

## Slide 6 · Takeaway (2:25 to 3:00)
So text retention is a poor proxy for oversight. Successor reviews should compare authority directly, what the new model may do without asking next to what the old one could, and check the change notes against that. Gemini shows the same split, and a second model agreed with 83 percent of my judge's verdicts. The whole study cost about two dollars, and every step reruns with one command. The words survive. The authority doesn't. Thank you.
