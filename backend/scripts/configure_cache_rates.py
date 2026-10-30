"""Reviewed 2026-10-30 rates, applied explicitly; never a runtime price fallback.

USD per million except Scaleway's EUR list rates. Sources:
https://docs.mistral.ai/inference/pricing
https://docs.mistral.ai/inference/regional-inference (1.1x EU route)
https://developers.openai.com/api/docs/pricing
https://platform.claude.com/docs/en/about-claude/pricing
https://www.scaleway.com/en/pricing/model-as-a-service/

Scaleway is converted using the application's configured USD/EUR estimate and
records that conversion. No historical usage is repriced. Unknown Mistral and
Scaleway write tariffs remain unknown. Re-running skips already reviewed rows.
"""
import argparse
import asyncio
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import settings
from app.db.session import async_session_factory, engine
from app.models import CatalogueModel, CatalogueSettings

# id: provider, expected provider model id, cached reads, default writes, TTLs, optional corrected base rates
RATES = {
    'mistral-large-4': ('mistral', 'mistral-large-4', .077, None, {}, None),
    'glm-5.3-mistral': ('mistral', 'zai-glm-5-3', .154, None, {}, None),
    'glm-5.3-flash-mistral': ('mistral', 'zai-glm-5-3-flash', .033, None, {}, None),
    'deepseek-v4.1-flash-1017-mistral': ('mistral', 'deepseek-v4-1-flash-1017', .0077, None, {}, None),
    'mistral-medium-3-5': ('mistral', 'mistral-medium-3-5', .165, None, {}, (1.65, 8.25)),
    'mistral-small-2603': ('mistral', 'mistral-small-2603', .0165, None, {}, (.165, .66)),
    'gpt-6-astra': ('openai', 'gpt-6-astra', 1, 12.5, {'30m': 12.5, '12h': 25}, None),
    'gpt-6.1-sol': ('openai', 'gpt-6.1-sol', .1, 2.5, {'30m': 2.5, '12h': 5}, None),
    'gpt-6-luna': ('openai', 'gpt-6-luna', .01, .125, {'30m': .125, '12h': .25}, None),
    'claude-fable-5': ('anthropic', 'claude-fable-5', 1, 12.5, {'5m': 12.5, '1h': 20}, None),
    'claude-opus-4-8': ('anthropic', 'claude-opus-4-8', .5, 6.25, {'5m': 6.25, '1h': 10}, None),
    'claude-sonnet-5': ('anthropic', 'claude-sonnet-5', .2, 2.5, {'5m': 2.5, '1h': 4}, None),
    'claude-haiku-4-5': ('anthropic', 'claude-haiku-4-5', .1, 1.25, {'5m': 1.25, '1h': 2}, None),
}


def reviewed_configuration(row, fx):
    current = dict(row.configuration)
    if current.get('pricing_review'):
        return None
    if any(current.get(key) is not None for key in ('cost_per_1k_cache_read', 'cost_per_1k_cache_write')) or current.get('cache_write_rates'):
        raise ValueError(f'{row.id}: existing cache prices require manual review; no overwrite performed.')
    if row.id == 'deepseek-v4-flash-0731':
        if row.provider != 'scaleway' or row.provider_model_id != row.id or fx <= 0:
            raise ValueError('Scaleway route or USD/EUR estimate differs from the reviewed configuration.')
        current.update(cost_per_1k_in=.40 / fx / 1000, cost_per_1k_out=.80 / fx / 1000,
                       cost_per_1k_cache_read=.08 / fx / 1000)
        evidence = {'source_currency': 'EUR', 'list_input_per_million': .40, 'list_output_per_million': .80,
                    'list_cache_read_per_million': .08, 'usd_to_eur_estimate': fx,
                    'source': 'https://www.scaleway.com/en/pricing/model-as-a-service/'}
    else:
        provider, external, read, write, ttls, base = RATES[row.id]
        if (row.provider, row.provider_model_id) != (provider, external):
            raise ValueError(f'{row.id}: provider route differs from reviewed evidence.')
        current.update(cost_per_1k_cache_read=read / 1000, cost_per_1k_cache_write=write / 1000 if write is not None else None,
                       cache_write_rates={ttl: rate / 1000 for ttl, rate in ttls.items()})
        if base:
            current.update(cost_per_1k_in=base[0] / 1000, cost_per_1k_out=base[1] / 1000)
        evidence = {'source_currency': 'USD', 'regional_multiplier': 1.1 if provider == 'mistral' else 1,
                    'source': {'mistral': 'https://docs.mistral.ai/inference/pricing', 'openai': 'https://developers.openai.com/api/docs/pricing',
                               'anthropic': 'https://platform.claude.com/docs/en/about-claude/pricing'}[provider]}
    current['pricing_review'] = {**evidence, 'reviewed_on': '2026-10-30', 'applied_at': datetime.now(UTC).isoformat()}
    return current


async def main(apply=False):
    try:
        async with async_session_factory() as db, db.begin():
            state = await db.scalar(select(CatalogueSettings).where(CatalogueSettings.id == 1).with_for_update())
            rows = (await db.scalars(select(CatalogueModel).where(CatalogueModel.id.in_([*RATES, 'deepseek-v4-flash-0731'])).with_for_update())).all()
            changed = 0
            for row in rows:
                config = reviewed_configuration(row, settings.usd_to_eur_rate)
                if config is None:
                    continue
                print(f'{row.id}: USD/million input={config.get("cost_per_1k_in", 0)*1000:g}, output={config.get("cost_per_1k_out", 0)*1000:g}, cached_read={config["cost_per_1k_cache_read"]*1000:g}')
                if apply:
                    row.configuration = config
                    row.revision += 1
                    row.updated_by = 'reviewed-cache-prices-2026-10-30'
                changed += 1
            if changed and apply:
                state.generation += 1
            print(f'{changed} model configurations {"updated" if apply else "previewed"}; historical usage unchanged.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    asyncio.run(main(parser.parse_args().apply))
