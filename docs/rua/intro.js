'use strict';
const film=$('#film');
$$('button[data-chapter]').forEach(b=>b.onclick=()=>jumpVideo(film,Number(b.dataset.chapter),true));
film.ontimeupdate=()=>$$('button[data-chapter]').forEach((b,i)=>b.classList.toggle('active',film.currentTime>=Number(b.dataset.chapter)&&film.currentTime<[60,152.5,240][i]));
