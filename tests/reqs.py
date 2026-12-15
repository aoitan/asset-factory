R={
"harbor":dict(kind="facility",description="a small harbor: a wooden pier on posts, with one small rowing boat tied beside it",must_have=[dict(what="boat",count=1),dict(what="wooden pier",count=1)],civ_color=True),
"market":dict(kind="facility",description="an open market with three separate stalls, each with a striped cloth canopy over a counter with goods",must_have=[dict(what="market stall",count=3)],civ_color=True),
"wheat":dict(kind="terrain",description="a ripe golden wheat field in neat rows",must_have=["wheat"]),
"ironmine":dict(kind="terrain",description="a dark rocky hill with one square mine entrance framed by timber, and a small pile of iron ore in front",must_have=[dict(what="mine entrance",count=1)]),
"archer":dict(kind="unit",description="one archer standing and aiming a longbow to the side, hood and quiver",must_have=[dict(what="person",count=1),dict(what="bow",count=1)]),
"cavalry":dict(kind="unit",description="one knight with a lance riding one horse, side view",must_have=[dict(what="horse",count=1),dict(what="rider",count=1)]),
"trade":dict(kind="icon",description="trade: two curved arrows circling around one gold coin",must_have=[dict(what="arrow",count=2)]),
"warning":dict(kind="icon",description="warning: a triangle with a bold exclamation mark inside",must_have=[dict(what="triangle",count=1)])}
for k,v in R.items(): v.update(name=k,seed=1)
