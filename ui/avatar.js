/* Approved point-cloud artwork, rendered locally with automatic speech motion. */
(() => {
  'use strict';
  const profiles = Object.freeze({
    zuzu: {name:'Zuzu', gender:'woman', hair:'long', face:'oval', tone:'244,232,225',
      gemini:'Aoede', kokoro:'af_sarah', deepgram:'flux-hannah-en', mole:true, smile:.75},
    mira: {name:'Mira', gender:'woman', hair:'bob', face:'heart', tone:'223,235,247',
      gemini:'Zephyr', kokoro:'bf_emma', deepgram:'flux-brooke-en', mole:false, smile:.55},
    adam: {name:'Adam', gender:'man', hair:'short', face:'square', tone:'227,234,239',
      gemini:'Charon', kokoro:'am_michael', deepgram:'flux-cole-en', mole:false, smile:.18},
    rami: {name:'Rami', gender:'man', hair:'curl', face:'long', tone:'237,222,210',
      gemini:'Puck', kokoro:'bm_george', deepgram:'flux-sean-en', mole:false, smile:.26}
  });
  const canvas=document.getElementById('avatarCanvas');
  if(!canvas) return;
  const ctx=canvas.getContext('2d', {alpha:true});
  if(!ctx) return;
  const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  let selected='zuzu', expression='smile', expressionUntil=0, audioLevel=0, audioAt=0;
  let frame=0, lastDraw=0;
  const original=new Image();original.src='/assets/zuzu-approved.png';
  const companions=new Image();companions.src='/assets/companions-approved.png';
  const index={zuzu:0,mira:1,adam:2,rami:3};
  function draw(id,time,context=ctx,preview=false){
    const size=context.canvas.width,h=context.canvas.height;
    context.clearRect(0,0,size,h);
    const n=index[id]||0,atlas=n===0?original:companions;
    if(!atlas.complete||!atlas.naturalWidth)return;
    const sw=n===0?atlas.naturalWidth:atlas.naturalWidth/3,sh=atlas.naturalHeight;
    const sx=n===0?0:(n-1)*sw,sy=0;
    const speaking=!preview&&document.body.classList.contains('speaking');
    const emotion=time<expressionUntil?expression:'smile';
    const yaw=preview||reduced?0:Math.sin(time*.00065)*.24;
    const mouthY=n===0?.655:n===1?.67:.665;
    const open=speaking?(.008+Math.abs(Math.sin(time*.019))*.014+audioLevel*.025):0;
    context.save();context.translate(size/2,h/2);
    context.rotate(preview||reduced?0:Math.sin(time*.00042)*.022);
    // A shallow curved mesh gives the approved artwork visible, continuous head turns.
    const bands=preview?1:48, columns=preview?1:32;
    for(let i=0;i<bands;i++){
      const u=i/bands,band=sh/bands;
      const jaw=Math.exp(-Math.pow((u-mouthY-.06)/.07,2));
      const brow=Math.exp(-Math.pow((u-.31)/.025,2));
      const shift=(open*jaw+(emotion==='laugh'&&speaking?.008*jaw:0)+(emotion==='frown'?.003*brow:0))*h;
      const eyeY=n===0?.45:.45;
      const blink=!preview&&time%6200>6080;
      const eye=blink?Math.exp(-Math.pow((u-eyeY)/.012,2))*.001:0;
      for(let j=0;j<columns;j++){
        const v=j/columns, next=(j+1)/columns;
        const project=x=>{
          const nx=(x-.5)*2,ny=(u-.48)*2;
          const depth=Math.sqrt(Math.max(0,1-nx*nx-ny*ny))*.19*size;
          return (x-.5)*size*Math.cos(yaw)+depth*Math.sin(yaw);
        };
        const left=project(v),right=project(next);
        context.drawImage(atlas,sx+j*sw/columns,sy+i*band,sw/columns,band,
          left,-h/2+u*h+shift+eye*h,right-left+.5,h/bands+.5);
      }
    }
    context.restore();
    audioLevel*=.95;
  }
  function tick(now){
    frame=requestAnimationFrame(tick);
    if(document.hidden||now-lastDraw<40)return;
    lastDraw=now;draw(selected,now);
  }
  frame=requestAnimationFrame(tick);
  const api={
    profiles,
    select(id){if(!profiles[id])return;selected=id;canvas.setAttribute('aria-label',`Animated portrait of ${profiles[id].name}`);draw(id,performance.now());},
    setExpression(value,duration=3000){if(!['smile','laugh','frown'].includes(value))return;expression=value;expressionUntil=performance.now()+duration;},
    setAudioLevel(level){audioLevel=Math.max(0,Math.min(1,Number(level)||0));audioAt=performance.now();},
    thumbnail(target,id){if(!target?.getContext||!profiles[id])return;const atlas=id==='zuzu'?original:companions;const render=()=>draw(id,0,target.getContext('2d'),true);if(atlas.complete&&atlas.naturalWidth)render();else atlas.addEventListener('load',render,{once:true});},
    dispose(){cancelAnimationFrame(frame);}
  };
  window.ZuzuAvatar=api;
})();
