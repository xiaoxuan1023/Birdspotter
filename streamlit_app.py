"""Explore the BirdSpotter databases through three Streamlit views."""

import argparse
import sqlite3
from calendar import month_name
from contextlib import closing
from pathlib import Path

import streamlit as st

from birdspotter import connect_read, metadata, recommend_multi
from recommendations import get_knowledge


HOTSPOTS = 'Find hotspots'
DISCOVERY = 'Discover new birds'
SIMILAR = 'Compare distributions'
DATA_PAIRS = (
    ('us_birds.sqlite', 'knowledge.sqlite'),
    ('review_hotspots.sqlite', 'review_knowledge.sqlite'),
    ('demo.sqlite', 'demo_knowledge.sqlite'),
)


def database_paths():
    """Prefer the nationwide pair, then the real review pair, then the demo."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sites', type=Path)
    parser.add_argument('--knowledge', type=Path)
    args = parser.parse_args()
    if args.sites or args.knowledge:
        if args.sites is None or args.knowledge is None:
            raise ValueError('Provide both --sites and --knowledge.')
        return args.sites, args.knowledge
    data = Path(__file__).with_name('data')
    for sites_name, knowledge_name in DATA_PAIRS:
        pair = data / sites_name, data / knowledge_name
        if all(path.is_file() for path in pair):
            return pair
    raise ValueError('Prepare the eBird databases or run python3 demo.py. Follow the README quick start.')


def dataset_label(site_meta, knowledge_meta, states):
    """Check the pair and identify the scope shown to the user."""
    match_keys = ('species', 'unique_complete_checklists', 'rows_read')
    if any(site_meta['stats'].get(k) != knowledge_meta['stats'].get(k) for k in match_keys):
        raise ValueError('Choose matching hotspot and knowledge databases.')
    for key in ('sample', 'synthetic', 'review'):
        if bool(site_meta.get(key)) != bool(knowledge_meta.get(key)):
            raise ValueError('Choose matching hotspot and knowledge databases.')
    if site_meta.get('synthetic'):
        return 'Synthetic demo · fictional hotspots and checklists'
    if site_meta.get('review'):
        return 'Real eBird review data · 23 selected hotspots and 14 species · 2023–2025'
    if site_meta.get('sample'):
        return 'Sample eBird data · 2023–2025'
    region = states[0] if len(states) == 1 else 'U.S.'
    return f'eBird Basic Dataset · {region} public hotspots · 2023–2025 study window'


def show_hotspots(rows, real_data):
    table = [
        {
            'Hotspot': row['name'],
            'State': row['state'],
            'Species reported': f"{row['coverage']}/{row['target_count']}",
            'Checklists': row['checklists'],
            'Reporting by species': ' · '.join(
                f"{bird['common']} {bird['seen']}/{row['checklists']} ({bird['frequency']:.0%})"
                for bird in row['bird_details']
            ),
        }
        for row in rows
    ]
    if real_data:
        for entry, row in zip(table, rows):
            entry['eBird'] = row['ebird_url']
    st.dataframe(table, hide_index=True, column_config={
        'eBird': st.column_config.LinkColumn('eBird', display_text='Open hotspot'),
    })
    st.caption('Counts are from represented complete checklists. A site may have records for different targets on different checklists.')


def show_birds(rows, mode):
    heading = 'Shared checklists' if mode == DISCOVERY else 'Top overlapping state/month bins'
    table = []
    for row in rows:
        if mode == DISCOVERY:
            evidence = [f"{item['common']} ({item['shared']:,})" for item in row['evidence']]
        else:
            evidence = [f"{item['state']} {month_name[item['month']]}" for item in row['evidence']]
        table.append({
            'Species': row['common'],
            'Scientific name': row['scientific'],
            'Score': round(row['score'], 4),
            heading: ' · '.join(evidence),
        })
    st.dataframe(table, hide_index=True)
    if mode == DISCOVERY:
        st.caption('Scores use co-occurrence across the entire graph. State and month narrow candidate availability.')
    else:
        st.caption('Scores compare historical reporting by state and month.')


def main():
    st.set_page_config(page_title='BirdSpotter', layout='wide')
    st.title('BirdSpotter')
    try:
        sites, knowledge = database_paths()
        site_meta = metadata(sites)
        model = get_knowledge(knowledge)
        with closing(connect_read(sites)) as db:
            states = [row[0] for row in db.execute('SELECT DISTINCT state FROM hotspots ORDER BY state')]
        label = dataset_label(site_meta, model.metadata, states)
    except (OSError, ValueError, sqlite3.Error) as exc:
        st.error(f'Unable to load BirdSpotter data. {exc}')
        return
    st.caption(label)
    mode = st.radio('Explore', (HOTSPOTS, DISCOVERY, SIMILAR), horizontal=True)
    species = {
        row['scientific']: f"{row['common']} · {row['scientific']}"
        for bird, row in model.birds.items() if bird in model.marginals
    }
    options = sorted(species, key=species.get)
    with st.form(f'{mode} query'):
        if mode == SIMILAR:
            target = st.selectbox('Target species', options, format_func=species.get)
        else:
            question = 'Target species' if mode == HOTSPOTS else 'Species already seen'
            birds = st.multiselect(question, options, format_func=species.get, max_selections=20)
            state_column, month_column = st.columns(2)
            state = state_column.selectbox('State', ['', *states], format_func=lambda code: code or 'All states')
            month = month_column.selectbox('Month', range(13), format_func=lambda i: month_name[i] or 'All months')
        top = st.number_input('Maximum results', min_value=1, max_value=100, value=10, step=1)
        require_all = mode == HOTSPOTS and st.checkbox('Only show hotspots with every target species')
        submitted = st.form_submit_button('Show results', type='primary')
    if not submitted:
        return
    try:
        if mode == HOTSPOTS:
            rows = recommend_multi(sites, birds, month=month, state=state, top=top, require_all=require_all)
        elif mode == DISCOVERY:
            rows = model.new_birds(birds, state=state, month=month, top=top)
        else:
            rows = model.similar_birds(target, top=top)
    except (OSError, ValueError, sqlite3.Error) as exc:
        st.error(str(exc))
        return
    if not rows:
        st.info('No results match this query. Try a different species or a broader filter.')
    elif mode == HOTSPOTS:
        show_hotspots(rows, real_data=not site_meta.get('synthetic'))
    else:
        show_birds(rows, mode)


if __name__ == '__main__':
    main()
