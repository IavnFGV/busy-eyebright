// The words of the agents are Markdown from logs. Here it becomes elements with only text inside: HTML stays letters, a picture stays a link.
// Ordinary text must live through it: masks (*.py, src/**), names (_a, __init__), pipes of commands. el, aim, link and linked are in page.html.
const MD=(()=>{
  // Inside a pair of marks: code as a whole, or anything that is not the end. The two never overlap, so a pair without its end costs little.
  const inside=(end,most,stop='')=>`((?:\`[^\`\\n]*\`|(?!${end})[^\`${stop}]){1,${most}}?)`,first='(?=[\\p{L}\\p{N}«"“\'(\\[~`$€+№]|\\p{Extended_Pictographic})';
  const before='(?<![\\p{L}\\p{N}_*/\\\\.])',to='\\(((?:[^()\\n]|\\([^()\\n]*\\)){1,500})\\)';
  return new RegExp([
    '(?<!`)(`{1,3})(?!`)([^\\n]{1,2000}?)(?<!`)\\1(?!`)',                                                               // 1 2 code
    `!\\[([^\\]\\n]{0,300})\\]${to}`,                                                                                    // 3 4 a picture
    `(\\[[^\\]\\n]{1,300}\\]${to}|https?:\\/\\/[^\\s<>"«»\`]+)`,                                                         // 5 (6) a link
    '(?<![\\p{L}\\p{N}_:/\\\\.])\\\\([*_`~#>|])',                                                                        // 7 a mark that is meant as a letter
    `${before}\\*\\*\\*${first}${inside('\\*',1500)}(?<=[^\\s/\\\\])\\*\\*\\*(?!\\*)`,                                   // 8 bold and italic
    `${before}\\*\\*(?=[^\\s*/\\\\,;)])${inside('\\*\\*|\\n\\n',1500)}(?<=[^\\s/\\\\])\\*\\*(?![/\\\\*]|\\.\\p{L})`,     // 9 bold
    `${before}\\*${first}${inside('\\*',500,'\\n')}(?<=[^\\s/\\\\_-])\\*(?![\\p{L}\\p{N}_*/\\\\]|\\.\\p{L})`,            // 10 italic
    `(?<![\\p{L}\\p{N}_*/\\\\.-])_${first}${inside('_',500,'\\n')}(?<=[^\\s/\\\\-])_(?![\\p{L}\\p{N}_*/\\\\(-]|\\.\\p{L})`, // 11 italic
    `(?<!~)~~(?=[^\\s~/\\\\])${inside('~~',500,'\\n')}(?<=\\S)~~(?!~)`].join('|'),'gu')})();                             // 12 struck out
const FENCE=/^\s*(`{3,}|~{3,})([^`]*)$/,HEAD=/^ {0,3}(#{1,6})\s+(\S.*)$/,RULE=/^ {0,3}(?:-(?:\s*-){2,}|\*{3,}|_{3,})\s*$/,QUOTE=/^ {0,3}> ?/,ITEM=/^(\s*)(?!\*\s+\*(?:\s|$))([-*•]|(\d{1,3})[.)])(?:\s+(.*)|)$/,ROW=/^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$/;        // * * * * * is a time of cron

function inline(e,text,of){let done=0;const put=(tag,t)=>inline(el(tag),t,of);
  for(const m of text.matchAll(MD)){const at=m.index;if(at>done)linked(e,text.slice(done,at),of);done=at+m[0].length;
    if(m[1]){const c=el('code'),t=m[1].length>1?m[2].replace(/^ (.*) $/,'$1'):m[2],to=aim(t);c.append(to?link(to,t,of):t);e.append(c)}
    else if(m[4])linked(e,`[${m[3].trim()||m[4]}](${m[4]})`,of);
    else if(m[5])linked(e,m[5],of);
    else if(m[7])e.append(m[7]);
    else if(m[8]){const b=el('b');b.append(put('em',m[8]));e.append(b)}
    else e.append(m[9]?put('b',m[9]):m[12]?put('s',m[12]):put('em',m[10]||m[11]))}
  if(done<text.length)linked(e,text.slice(done),of);return e}

// The same words without the marks, for a line of a card.
const bare=text=>text.replace(/^\s*(?:#{1,6}|>|[-*•](?: \[[ xX]\])?)\s+/gm,'').replace(MD,(all,_,code,alt,src,web,__,mark,...x)=>code??(src?alt||src:web?/^\[([^\]]+)\]\(/.exec(web)?.[1]??web:mark??bare(x.slice(0,5).find(t=>t!=null)||'')));

const deep=l=>/^\s*/.exec(l)[0].replace(/\t/g,'    ').length,shallow=(l,n)=>{const s=/^\s*/.exec(l)[0];return s.replace(/\t/g,'    ').slice(n)+l.slice(s.length)};
// A pipe inside code does not end a cell, unless the row comes out right only when it does. Nothing is lost: what is over goes to the last cell.
function cells(l,n){const cut=re=>{const c=[''];for(const t of l.trim().replace(/^\|/,'').match(re)||[])if(t=='|')c.push('');else c[c.length-1]+=t.replace(/\\\|/g,'|');if(c.length>1&&!c.at(-1).trim())c.pop();return c.map(x=>x.trim())};
  let c=cut(/`[^`]*`|\\\||[^|`\\]+|[^]/g);if(n&&c.length!=n){const d=cut(/\\\||[^|\\]+|[^]/g);if(d.length==n)c=d}
  return n&&c.length>n?[...c.slice(0,n-1),c.slice(n-1).join(' | ')]:c}
const tabled=(L,i)=>L[i].includes('|')&&L[i+1]?.includes('|')&&ROW.test(L[i+1].trim())&&cells(L[i]).length==cells(L[i+1]).length;

function table(L,i,e,of){const names=cells(L[i]),n=names.length,sides=cells(L[i+1]).map(s=>/^:.*:$/.test(s)?'center':/:$/.test(s)?'right':''),t=el('table'),h=el('thead'),b=el('tbody'),box=el('div','scroll');
  const row=(tag,all)=>{const r=el('tr');for(let k=0;k<n;k++){const c=inline(el(tag),all[k]||'',of);if(sides[k])c.style.textAlign=sides[k];if(all[k]?.length>30)c.className='long';r.append(c)}return r};
  h.append(row('th',names));for(i+=2;i<L.length&&L[i].includes('|')&&L[i].trim();i++)b.append(row('td',cells(L[i],n)));
  t.append(h,b);box.append(t);e.append(box);return i}

function list(L,i,e,of,depth){const [,,mark,number]=ITEM.exec(L[i]),kind=number?mark.at(-1):mark,l=el(number?'ol':'ul');let first,last;
  for(let m;i<L.length&&(m=ITEM.exec(L[i]))&&!RULE.test(L[i])&&(m[3]?m[2].at(-1):m[2])==kind;){
    const base=deep(L[i]),li=el('li'),body=[],box=/^\[([ xX])\](?:\s+|$)/.exec(m[4]||'');
    for(i++;i<L.length;){let k=i;while(k<L.length&&!L[k].trim())k++;if(k==L.length||deep(L[k])<=base)break;for(;i<=k;i++)body.push(L[i])}
    if(number){const n=+m[3];last=n===first?last+1:n;first??=n;li.value=last}                                     // the numbers as they are written; "1. 1. 1." is counted
    if(box){const c=el('input');c.type='checkbox';c.disabled=true;c.checked=box[1]!=' ';li.className='todo';li.append(c)}
    const off=body.reduce((n,x)=>x.trim()?Math.min(n,deep(x)):n,mark.length+base+1);
    blocks(li,[(m[4]||'').slice(box?box[0].length:0),...body.map(x=>shallow(x,off))],of,depth+1);l.append(li);
    let k=i;while(k<L.length&&!L[k].trim())k++;if(k<L.length&&ITEM.test(L[k]))i=k}
  e.append(l);return i}

function blocks(e,L,of,depth=0){const opens=i=>FENCE.test(L[i])||HEAD.test(L[i])||RULE.test(L[i])||depth<9&&(QUOTE.test(L[i])||ITEM.test(L[i]))||tabled(L,i);
  for(let i=0;i<L.length;){const l=L[i];let m;
    if(!l.trim())i++;
    else if(m=FENCE.exec(l)){const own=[],n=deep(l),end=new RegExp(`^\\s*${m[1][0]}{${m[1].length},}\\s*$`);for(i++;i<L.length&&!end.test(L[i]);i++)own.push(L[i].slice(Math.min(n,/^ */.exec(L[i])[0].length)));i++;e.append(el('pre','',own.join('\n')))}  // without its end it goes on to the end of the words
    else if(m=HEAD.exec(l)){e.append(inline(el('h'+Math.min(m[1].length+2,5)),m[2].trimEnd().replace(/ #+$/,''),of));i++}
    else if(RULE.test(l)){e.append(el('hr'));i++}
    else if(depth<9&&QUOTE.test(l)){const own=[];for(;i<L.length&&QUOTE.test(L[i]);i++)own.push(L[i].replace(QUOTE,''));const q=el('blockquote');blocks(q,own,of,depth+1);e.append(q)}
    else if(tabled(L,i))i=table(L,i,e,of);
    else if(depth<9&&ITEM.test(l))i=list(L,i,e,of,depth);
    else{const own=[l];for(i++;i<L.length&&L[i].trim()&&!opens(i);i++)own.push(L[i]);e.append(inline(el('p'),own.join('\n'),of))}}}
function words(e,text,of){e.className+=' md';blocks(e,text.replace(/\r\n?/g,'\n').split('\n'),of);return e}
