from pathlib import Path
import sqlite3
import pandas as pd
import geopandas as gpd
import pyogrio
import folium
import altair as alt
import streamlit as st
from streamlit_folium import st_folium
from shapely.ops import unary_union
from folium.plugins import Fullscreen

st.set_page_config(page_title='Dinámica glaciar 2016–2026', layout='wide', page_icon='🏔️')
D = Path(__file__).resolve().parent / 'datos'
DB = D / 'BD_GLACIARES.sqlite'
M = D / 'TB_MICROCUENCAS.gpkg'
G = D / 'VISOR_GLACIARES.gpkg'
YEARS = list(range(2016,2027))
COLORS = ['#1f77b4','#ff7f0e','#2ca02c']
SOURCES = ['INAIGEM','Pacheco–Seehaus','Sentinel-2 / GEE']
YEAR_COLORS = dict(zip(YEARS, ['#00BFFF','#FFAA00','#FF65B3','#00D084','#B79AFF','#FF6347','#F4E04D','#50E3E6','#E891FF','#A3E635','#FF1744']))

def year_layer(m,g,year,primary=False):
    if g.empty: return
    color=YEAR_COLORS[year]
    data=g.to_crs(4326).to_json()
    group=folium.FeatureGroup(name=f'Glaciar {year}')
    folium.GeoJson(data,style_function=lambda f:{'color':'#263238','weight':5 if primary else 4,'fill':False,'opacity':.95},interactive=False).add_to(group)
    folium.GeoJson(data,style_function=lambda f:{'color':color,'weight':2.8 if primary else 2,'fillColor':color,'fillOpacity':.22 if primary else 0,'dashArray':None if primary else '7 4'},tooltip=f'Glaciar {year}').add_to(group)
    group.add_to(m)


def norm(s):
    return s.astype('string').str.strip().str.replace(r'^([0-9]+)\.0+$',r'\1',regex=True)

@st.cache_data
def table(name):
    with sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True) as c:
        d=pd.read_sql_query(f'SELECT * FROM "{name}"',c)
    for k in ['ID_MICRO','ID_UH']:
        if k in d: d[k]=norm(d[k])
    return d

@st.cache_data
def geo(path,layer,where=None,bbox=None):
    d=pyogrio.read_dataframe(path,layer=layer,where=where,bbox=bbox)
    for k in ['ID_MICRO','ID_UH']:
        if k in d: d[k]=norm(d[k])
    return d

def source(y):
    return SOURCES[0 if y in (2016,2020,2024) else 2 if y>=2025 else 1]

def layer(m,g,name,color,fill=.45,tooltip=None):
    if g.empty: return
    w=g.to_crs(4326)
    folium.GeoJson(w.to_json(),name=name,style_function=lambda f:{'color':color,'weight':1.4,'fillColor':color,'fillOpacity':fill},tooltip=folium.GeoJsonTooltip(fields=tooltip) if tooltip else None).add_to(m)

def basin_outline(m,g):
    data=g.to_crs(4326).to_json()
    group=folium.FeatureGroup(name='Límite de microcuenca')
    folium.GeoJson(data,style_function=lambda f:{'color':'#202020','weight':5,'fill':False,'opacity':1},interactive=False).add_to(group)
    folium.GeoJson(data,style_function=lambda f:{'color':'#FFFFFF','weight':2.5,'fill':False,'opacity':1},interactive=False).add_to(group)
    group.add_to(m)

def download(d,name):
    st.download_button('Descargar CSV',d.to_csv(index=False).encode('utf-8-sig'),name,'text/csv',key=name)

for p in [DB,M,G]:
    if not p.exists(): st.error(f'Archivo faltante: {p.name}'); st.stop()
series=table('TB_GLACIARES_MICROCUENCAS')
uh=geo(M,'TB_UH')
meta=table('TB_MICROCUENCAS')
# La geometría es la referencia de nombres y áreas.
@st.cache_data
def metadata():
    d=pyogrio.read_dataframe(M,layer='TB_MICROCUENCAS',read_geometry=False)
    for k in ['ID_MICRO','ID_UH']: d[k]=norm(d[k])
    return d
meta=metadata()
hist=series.groupby('ID_MICRO').AREA_GLAC_KM2.max()
meta['HISTORICA']=meta.ID_MICRO.map(hist).fillna(0)>0
st.title('Visor de dinámica glaciar por microcuenca')
st.caption('2016–2026 · 11 unidades hidrográficas · Insumo para la similaridad hidrológica')
ids=uh.ID_UH.tolist()
if 'selected' not in st.session_state: st.session_state.selected=None
if 'generation' not in st.session_state: st.session_state.generation=0

def reset():
    st.session_state.selected=None
    st.session_state.search_error=''
    st.session_state.generation+=1

def search():
    q=st.session_state.search_id.strip()
    if q in set(meta.ID_MICRO):
        st.session_state.u=meta.loc[meta.ID_MICRO==q,'ID_UH'].iloc[0]
        st.session_state.selected=q
        st.session_state.generation+=1
        st.session_state.search_error=''
    else: st.session_state.search_error='ID_MICRO no encontrado.'

st.sidebar.header('Consulta')
u=st.sidebar.selectbox('Unidad hidrográfica',ids,key='u',on_change=reset,format_func=lambda x: str(uh.loc[uh.ID_UH==x,'NOM_UH'].iloc[0]))
sub=meta[meta.ID_UH==u]
name=str(uh.loc[uh.ID_UH==u,'NOM_UH'].iloc[0])
st.sidebar.caption(f'{len(sub)} microcuencas · {int(sub.HISTORICA.sum())} con presencia histórica')
st.sidebar.text_input('Buscar ID_MICRO',key='search_id',placeholder='Ej. 200005')
st.sidebar.button('Buscar microcuenca',on_click=search,use_container_width=True)
if st.session_state.get('search_error'): st.sidebar.warning(st.session_state.search_error)
st.sidebar.button('Mostrar todas las microcuencas',on_click=reset,use_container_width=True)
st.sidebar.divider()
st.sidebar.header('Cartografía')
base=st.sidebar.selectbox('Mapa base',['Relieve topográfico (Esri)','Imagen satelital (Esri)','OpenStreetMap'])

def legend(items):
    for color,label in items:
        st.sidebar.markdown(f'<span style="display:inline-block;width:13px;height:13px;background:{color};border:1px solid #52636a;border-radius:2px;margin-right:8px"></span>{label}',unsafe_allow_html=True)

def make_map(g):
    m=folium.Map(tiles=None,control_scale=True)
    if base=='OpenStreetMap': folium.TileLayer('OpenStreetMap').add_to(m)
    else:
        service='World_Topo_Map' if base.startswith('Relieve') else 'World_Imagery'
        folium.TileLayer(f'https://server.arcgisonline.com/ArcGIS/rest/services/{service}/MapServer/tile/{{z}}/{{y}}/{{x}}',attr='Tiles © Esri',name=base).add_to(m)
    b=g.to_crs(4326).total_bounds
    m.fit_bounds([[b[1],b[0]],[b[3],b[2]]],padding=(15,15))
    Fullscreen(position='topright').add_to(m)
    return m

mid=st.session_state.selected
if mid is not None and mid not in set(sub.ID_MICRO): mid=None
st.sidebar.subheader('Leyenda')
if mid is None:
    legend([('#367fae','Con presencia glaciar histórica'),('#639b78','Sin superficie glaciar registrada')])
    st.info('Azul: microcuencas con superficie glaciar registrada en al menos un año del periodo 2016–2026. Verde: sin registro glaciar durante el periodo.')
    st.subheader(f'Microcuencas de {name}')
    st.caption('Selecciona una microcuenca directamente en el mapa para consultar su dinámica glaciar.')
    bas=geo(M,'TB_MICROCUENCAS',f'ID_UH = {int(u)}').copy()
    bas['Presencia']=bas.ID_MICRO.map(hist).fillna(0).gt(0).map({True:'Con presencia histórica',False:'Sin registro'})
    m=make_map(bas)
    folium.GeoJson(bas[['ID_MICRO','Presencia','geometry']].to_crs(4326).to_json(),name='Microcuencas',style_function=lambda f:{'color':'#435c64','weight':0.8,'fillColor':'#367fae' if f['properties']['Presencia']=='Con presencia histórica' else '#639b78','fillOpacity':0.65},highlight_function=lambda f:{'weight':2.5,'fillOpacity':0.85},tooltip=folium.GeoJsonTooltip(fields=['ID_MICRO','Presencia'],aliases=['ID_MICRO','Presencia glaciar'])).add_to(m)
    event=st_folium(m,height=650,use_container_width=True,key=f'overview_{u}_{base}_{st.session_state.generation}',returned_objects=['last_active_drawing','last_object_clicked_tooltip','last_object_clicked'])
    drawing=event.get('last_active_drawing') or {}
    clicked=(drawing.get('properties') or {}).get('ID_MICRO')
    if clicked is None and event.get('last_object_clicked'):
        from shapely.geometry import Point
        pt=event['last_object_clicked']
        point=gpd.GeoSeries([Point(pt['lng'],pt['lat'])],crs=4326).to_crs(bas.crs).iloc[0]
        hits=bas[bas.geometry.covers(point)]
        if len(hits): clicked=hits.ID_MICRO.iloc[0]
    if clicked is not None and str(clicked) in set(sub.ID_MICRO):
        st.session_state.selected=str(clicked)
        st.rerun()
    st.stop()

legend([('#FFFFFF','Límite de microcuenca (borde oscuro)')])
st.sidebar.caption('Los colores de los años se muestran junto al mapa. La comparación de cambios tiene su propia leyenda.')
st.subheader(f'Microcuenca {mid} · {name}')
area=float(sub.loc[sub.ID_MICRO==mid,'AREA_MICRO_KM2'].iloc[0])
st.caption(f'Superficie de la microcuenca: {area:.4f} km²')
s=series[series.ID_MICRO==mid].sort_values('ANIO').copy()
annual=s[['ANIO','AREA_GLAC_KM2','ESTADO_REGISTRO']].copy()
if 'AREA_NO_EVAL_KM2' in s: annual['AREA_NO_EVAL_KM2']=s.AREA_NO_EVAL_KM2.where(s.ANIO>=2025)
annual['Fuente']=annual.ANIO.map(source)
annual['Cobertura (%)']=annual.AREA_GLAC_KM2/area*100
annual['Variación anual (km²)']=annual.AREA_GLAC_KM2.diff()
where=f'ID_MICRO = {int(mid)}'
bas=geo(M,'TB_MICROCUENCAS',where)
domain=unary_union(bas.geometry.tolist())
@st.cache_data
def glaciers(mid,year):
    return geo(G,'GLACIARES_INTERSECCION',f'ID_MICRO = {int(mid)} AND ANIO = {int(year)}')
st.subheader('Distribución espacial y evolución temporal')
controls=st.columns([1,2])
y=controls[0].selectbox('Año principal',YEARS,index=10,key=f'map_year_{mid}')
overlay=controls[1].multiselect('Años adicionales (contornos)',[v for v in YEARS if v!=y],default=[],key=f'overlay_{mid}_{y}')
left,right=st.columns([1.25,1],gap='medium')
with left:
    m=make_map(bas)
    basin_outline(m,bas[['geometry']])
    year_layer(m,glaciers(mid,y)[['geometry']],y,True)
    for yr in sorted(overlay):
        year_layer(m,glaciers(mid,yr)[['geometry']],yr)
    folium.LayerControl(collapsed=True,position='bottomright').add_to(m)
    st_folium(m,height=570,use_container_width=True,key=f'detail_{mid}_{y}_{base}_{overlay}',returned_objects=[])
    chips=[]
    for yr in [y]+sorted(overlay):
        col=YEAR_COLORS[yr]
        label=f'{yr} (principal)' if yr==y else str(yr)
        if glaciers(mid,yr).empty: label+=' · sin registro'
        line='solid' if yr==y else 'dashed'
        chips.append(f'<span style="display:inline-flex;align-items:center;gap:6px;margin:4px 12px 4px 0"><span style="background:#34434a;padding:7px 5px;border-radius:3px"><span style="display:block;width:25px;border-top:3px {line} {col}"></span></span>{label}</span>')
    st.markdown('<div style="display:flex;flex-wrap:wrap;font-size:13px">'+''.join(chips)+'</div>',unsafe_allow_html=True)
    st.caption('Relleno: año principal. Contornos discontinuos: años adicionales. Los límites coincidentes pueden ocultarse entre sí; desactiva capas para distinguirlos.')
with right:
    st.markdown('**Serie temporal de superficie glaciar**')
    basechart=alt.Chart(annual).encode(x=alt.X('ANIO:O',title='Año',axis=alt.Axis(labelAngle=0,labelFontSize=11,labelOverlap=False)),y=alt.Y('AREA_GLAC_KM2:Q',title='Superficie glaciar (km²)',scale=alt.Scale(zero=True),axis=alt.Axis(labelFontSize=12)),tooltip=['ANIO','Fuente',alt.Tooltip('AREA_GLAC_KM2:Q',title='Superficie (km²)',format='.6f'),alt.Tooltip('Cobertura (%):Q',format='.4f')])
    chart=basechart.mark_line(color='#729ab2',strokeWidth=2)+basechart.mark_point(filled=True,size=110,opacity=1).encode(color=alt.Color('Fuente:N',scale=alt.Scale(domain=SOURCES,range=COLORS),legend=alt.Legend(orient='bottom',direction='horizontal',columns=2,title=None,labelFontSize=11)),shape=alt.Shape('Fuente:N',scale=alt.Scale(domain=SOURCES,range=['circle','square','triangle-up']),legend=None))
    selected=basechart.transform_filter(alt.datum.ANIO==y).mark_point(filled=False,size=240,stroke='#263f4a',strokeWidth=2)
    st.altair_chart((chart+selected).properties(height=365).configure_axis(titleFontSize=12).configure_view(stroke=None),use_container_width=True)
    row=annual.loc[annual.ANIO==y].iloc[0]
    c1,c2=st.columns(2)
    c1.metric(f'Superficie {y}',f'{row.AREA_GLAC_KM2:.5f} km²')
    c2.metric('Cobertura glaciar',f"{row['Cobertura (%)']:.4f} %")
    st.caption(f'Fuente: {row.Fuente}')
    st.caption('El círculo exterior destaca el año principal del mapa. Los incrementos representan cambios cartográficos, no avances confirmados.')
st.divider()
st.subheader('Retroceso glaciar y tasas de cambio superficial')
c1,c2=st.columns(2)
a=c1.selectbox('Año inicial',YEARS[:-1],key='start_year')
ends=[v for v in YEARS if v>a]
b=c2.selectbox('Año final',ends,index=len(ends)-1,key=f'end_{a}')
A=float(annual.loc[annual.ANIO==a,'AREA_GLAC_KM2'].iloc[0]); B=float(annual.loc[annual.ANIO==b,'AREA_GLAC_KM2'].iloc[0]); loss=A-B
c=st.columns(4)
c[0].metric(f'Superficie {a}',f'{A:.5f} km²'); c[1].metric(f'Superficie {b}',f'{B:.5f} km²'); c[2].metric('Reducción neta',f'{loss:.5f} km²'); c[3].metric('Reducción relativa',f'{loss/A*100:.2f} %' if A>0 else 'No aplicable')
c=st.columns(2)
c[0].metric('Tasa media de retroceso',f'{loss/(b-a):.6f} km²/año'); c[1].metric('Tasa media relativa',f'{loss/A*100/(b-a):.3f} %/año' if A>0 else 'No aplicable')
st.caption('Reducción = superficie inicial − final. Las tasas se calculan dividiendo por los años transcurridos; valores negativos indican incremento cartografiado, no avance confirmado.')
if source(a)!=source(b): st.info('Los años seleccionados corresponden a fuentes distintas; interpretar las diferencias con cautela.')
if st.checkbox('Mostrar comparación espacial del periodo',True):
    ga=unary_union(glaciers(mid,a).geometry.tolist()); gb=unary_union(glaciers(mid,b).geometry.tolist())
    m2=make_map(bas); basin_outline(m2,bas[['geometry']])
    parts=[('Persistente',ga.intersection(gb),'#268b83'),(f'Solo {a}',ga.difference(gb),'#db823b'),(f'Solo {b}',gb.difference(ga),'#7548a8')]
    l,r=st.columns([1.1,1])
    for label,geom,color in parts:
        if not geom.is_empty and geom.area>0: layer(m2,gpd.GeoDataFrame({'geometry':[geom]},crs=bas.crs),label,color,.7)
    folium.LayerControl(collapsed=True,position='bottomright').add_to(m2)
    with l: st_folium(m2,height=470,use_container_width=True,key=f'compare_{mid}_{a}_{b}_{base}',returned_objects=[])
    with r:
        st.dataframe(pd.DataFrame([{'Clase':label,'Superficie (km²)':geom.area/1e6} for label,geom,color in parts]),hide_index=True,use_container_width=True)
        st.markdown('**Leyenda de comparación**')
        for label,geom,color in parts:
            st.markdown(f'<span style="display:inline-block;width:14px;height:14px;background:{color};margin-right:8px;border:1px solid #34434a"></span>{label}',unsafe_allow_html=True)
        st.caption('Diferencias cartográficas, no cambios físicos confirmados.')
st.subheader('Datos anuales de la microcuenca')
st.dataframe(annual.drop(columns=['ESTADO_REGISTRO','AREA_NO_EVAL_KM2'],errors='ignore'),hide_index=True,use_container_width=True)
download(annual.assign(ID_MICRO=mid,ID_UH=u),f'serie_{mid}.csv')
with st.expander('Información técnica, fuentes y limitaciones'):
    st.markdown('INAIGEM: 2016, 2020 y 2024. Pacheco-Ferrada y Seehaus: 2017–2019 y 2021–2023. Sentinel-2 / GEE: 2025–2026. Clasificación propia: NDSI P25 ≥ 0.40, agosto–septiembre, mínimo tres fechas válidas, 20 m. Calibración 2024: IoU 89.03 %, F1 94.20 %. No es validación independiente de 2025–2026.')
    st.markdown('Los ceros indican ausencia de superficie registrada, no ausencia confirmada de hielo. En 2025–2026 la clasificación se restringió a la zona de búsqueda y depende de la disponibilidad de observaciones válidas; la cobertura de observación no es completa. Los campos de control se conservan en la descarga CSV. Las tasas son superficiales, no desplazamientos del frente glaciar. Los cambios de fuente y la nieve estacional pueden afectar la comparación.')
    st.dataframe(table('TB_FUENTES_GLACIARES'),hide_index=True,use_container_width=True)
