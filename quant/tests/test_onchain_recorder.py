"""The recorder keeps only price outcomes and subscribes to exactly what it needs."""
from quant.scripts.onchain_recorder import dir_name, price_outcomes, targets

META = {'outcomes': [
    {'outcome': 27825, 'name': 'Recurring', 'description': 'class:priceBinary|underlying:BTC|expiry:20261108-0600|targetPrice:76012|period:1d'},
    {'outcome': 27830, 'name': 'Recurring Named Outcome', 'description': 'index:0'},
    {'outcome': 28503, 'name': 'template:binaryPrice', 'description': 'perp:xyz:XYZ100|seconds:60|threshold:26933|time:20261108-2100'},
    {'outcome': 22102, 'name': 'template:priceTouch', 'description': 'perp:xyz:CL|seconds:3|target:105|time:20261201-0000'},
    {'outcome': 27949, 'name': 'template:sportsContestWinner', 'description': 'competition:NBA|participantA:Phoenix Suns'},
]}


def test_only_price_outcomes_are_kept_with_their_underlying():
    got = {k: v[0] for k, v in price_outcomes(META).items()}
    assert got == {27825: 'BTC', 28503: 'xyz:XYZ100', 22102: 'xyz:CL'}


def test_subscriptions_cover_both_sides_and_each_underlying_once():
    subs = targets(price_outcomes(META), ['ETH'])
    assert ('l2Book', '#278250') in subs and ('trades', '#278251') in subs
    assert ('activeAssetCtx', 'BTC') in subs and ('activeAssetCtx', 'xyz:CL') in subs
    assert {('l2Book', 'ETH'), ('trades', 'ETH'), ('activeAssetCtx', 'ETH')} <= subs
    assert len(subs) == 3 * 3 + 3 + 3


def test_directory_names_are_plain():
    assert dir_name('xyz:XYZ100') == 'xyz_XYZ100' and dir_name('#278250') == 'o278250'
