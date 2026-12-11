"""Exercise the included eBird aggregates through the review workflows."""

from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

from birdspotter import metadata, recommend_multi
from demo import make_demo
from recommendations import BirdKnowledge


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def extracted_review_data(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp('review_data')
    archive_path = ROOT / 'review_data' / 'birdspotter-review.zip'
    if not archive_path.is_file():
        pytest.skip('Optional real review archive is not present')
    with ZipFile(archive_path) as archive:
        assert 'EBIRD_DATA_ACCESS_TERMS.txt' in archive.namelist()
        archive.extractall(data_dir)
    return data_dir / 'review_hotspots.sqlite', data_dir / 'review_knowledge.sqlite'


def test_review_archive_answers_all_three_queries(extracted_review_data):
    sites, knowledge = extracted_review_data
    sites_meta = metadata(sites)
    assert sites_meta['review'] and not sites_meta['synthetic']
    assert sites_meta['stats'] == {'species': 14, 'hotspots': 23}
    model = BirdKnowledge(knowledge)
    assert model.metadata['stats'] == sites_meta['stats']

    hotspots = recommend_multi(sites, ['Bald Eagle'], state='MI', month=5)
    erie = hotspots[0]
    assert erie['locality_id'] == 'L612903'
    assert (erie['seen'], erie['checklists']) == (231, 264)

    seen = ['American Robin', 'Northern Cardinal']
    discovered = model.new_birds(seen)
    assert discovered[0]['common'] == 'Blue Jay'
    assert all(row['common'] not in seen and row['evidence'] for row in discovered)

    neighbors = model.similar_birds('Bald Eagle')
    assert neighbors[0]['common'] == 'Mallard'
    assert 0 < neighbors[0]['score'] <= 1


def test_streamlit_submits_all_three_demo_queries(tmp_path, monkeypatch):
    testing = pytest.importorskip('streamlit.testing.v1')
    sites, knowledge = make_demo(tmp_path)
    app_path = ROOT / 'streamlit_app.py'
    monkeypatch.setattr(sys, 'argv', [str(app_path), '--sites', str(sites), '--knowledge', str(knowledge)])
    app = testing.AppTest.from_file(str(app_path)).run()
    assert not app.exception and not app.error
    assert 'Synthetic demo' in app.caption[0].value

    app.multiselect[0].set_value(['Haliaeetus leucocephalus'])
    app.selectbox[0].select('US-MI')
    app.selectbox[1].select(6)
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert app.dataframe[0].value['Hotspot'].str.contains('Synthetic hotspot LDEMO2').any()

    app.radio[0].set_value('Discover new birds').run()
    app.multiselect[0].set_value(['Turdus migratorius', 'Cardinalis cardinalis'])
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert 'Blue Jay' in app.dataframe[0].value['Species'].tolist()

    app.radio[0].set_value('Compare distributions').run()
    app.selectbox[0].select('Haliaeetus leucocephalus')
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert 'Osprey' in app.dataframe[0].value['Species'].tolist()
