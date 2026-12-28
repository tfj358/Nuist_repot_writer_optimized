const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({channel:'msedge', headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:980}});
    const errors = [], runs = [];
    const file = name => path.join(process.argv[3], name);
    page.on('pageerror', e => { errors.push(e.message); console.error(e.stack); });
    page.on('request', r => { if (r.url().endsWith('/run')) runs.push(r.postDataJSON()); });
    page.on('response', r => { if (r.status()>=400) console.error(r.status(), r.url()); });
    page.setDefaultTimeout(14000);
    await page.goto('http://127.0.0.1:'+process.argv[2]);
    await page.waitForFunction(()=>document.querySelector('#fCourseKey').options.length>3&&!reportModels.loading);
    const history = async name => {
      await page.click('#btnHistory');
      await page.locator('.task-item').filter({hasText:name}).first().click();
      await page.waitForFunction(name=>$('modal').hidden && !switching && !reportModels.loading &&
        $('fCourse').value===name, name);
    };
    await history('Course-A');
    await page.waitForSelector('#result');
    await page.fill('#pasteText','A only');
    await history('Course-B');
    assert.equal(await page.inputValue('#fExtra'),'');
    assert.equal(await page.inputValue('#pasteText'),'');
    assert.equal(await page.isVisible('#result'),false);
    assert.equal(await page.textContent('#log'),'');
    assert.equal(await page.isChecked('#fPhotos'),false);
    await page.click('#btnNewReport');
    await page.click('#newCourse');
    assert.equal(await page.inputValue('#fCourse'),'Course-B');
    assert.equal(await page.locator('#matList .mat').count(),0);
    await page.check('input[name=tplMode][value=custom]');
    const [picker] = await Promise.all([page.waitForEvent('filechooser'),page.click('#btnTplPick')]);
    await picker.setFiles(file('course.docx'));
    await page.selectOption('#tplMapList [data-field=course]','para:0');
    await page.click('#btnCover');
    await page.waitForFunction(()=>state.taskId&&!importing);
    const transfer = await page.evaluateHandle(()=>{
      const data = new DataTransfer();
      data.items.add(new File(['data'], 'notes.md'));
      return data;
    });
    await page.dispatchEvent('#dropzone','drop',{dataTransfer:transfer});
    await page.waitForFunction(()=>!importing&&state.materials.length===1);
    await page.setInputFiles('#templateInput',file('course.docx'));
    await page.waitForFunction(()=>!importing&&!!state.template);
    await page.click('[data-role=image] .group-up');
    assert.equal(await page.locator('.mat-group-title').first().getAttribute('data-role'),'image');
    assert.equal(await page.inputValue('#fLabMode'),'自动');
    for (const m of ['智能仿真','ModelSim','ngspice','本地求解','关闭','仅设计图']) {
      await page.selectOption('#fLabMode',m);
      assert.equal(await page.inputValue('#fLabMode'),m);
    }
    assert.equal(await page.inputValue('#fSimCycles'),'512');
    await page.selectOption('#fSimCycles','1024');
    await page.selectOption('#fLabMode','Multisim');
    await page.selectOption('#fCircuitMode','锁定复现');
    await page.check('#fCross');
    await page.selectOption('#fLabMode','仅设计图');
    await page.fill('#fSimBudget','85000');
    await page.selectOption('#fCoverMode','独立封面');
    await page.uncheck('#fContent');
    await page.uncheck('#fPdf');
    let failures = 0;
    await page.route('**/log?from=*', r => failures++===0 ? r.abort() : r.continue());
    await page.click('#btnRun');
    await page.waitForSelector('#result');
    assert(failures>=2);
    assert.equal(runs.length,1);
    assert.equal(runs[0].sim_cycles,1024);
    assert.equal(runs[0].sim_budget,85000);
    assert.equal(runs[0].circuit_mode,'锁定复现');
    assert.equal(runs[0].sim_cross,true);
    assert.equal(runs[0].strategy,'均衡');
    assert.equal(runs[0].detail,'标准');
    assert.equal(runs[0].lab_mode,'仅设计图');
    assert.equal(runs[0].cover_mode,'独立封面');
    assert.equal(runs[0].image_review,false);
    assert.equal(runs[0].paste_text,'');
    await page.click('#btnNewNotes');
    await page.click('#newBlank');
    await page.fill('#nCourse','New');
    await page.keyboard.press('Control+Enter');
    let chapterReads = 0;
    page.on('request', r => { if (r.url().endsWith('/chapters')) chapterReads++; });
    let first = true;
    await page.route('**/api/note/task', async r=>{
      if(first) {first=false;await new Promise(resolve=>setTimeout(resolve,400));}
      await r.continue();
    });
    await page.setInputFiles('#nCourseInput',file('course.docx'));
    await page.setInputFiles('#nPaperInput',file('photo.png'));
    await page.waitForFunction(()=>!noteWrites && noteState.materials.length===2 &&
      document.querySelectorAll('#nChapterList input').length===2 && !noteModels.loading);
    assert.equal(runs.length,1);
    await page.locator('#nChapterList input').last().uncheck();
    await page.fill('#nChapterCustom','自定义');
    await page.fill('#nChapterCustom','');
    await page.uncheck('#nContent');
    await page.uncheck('#nPdf');
    const beforeRun = chapterReads;
    await page.keyboard.press('Control+Enter');
    await page.waitForSelector('#nResult');
    assert.equal(chapterReads, beforeRun, 'Starting notes must not re-read chapters');
    assert.equal(runs.length,2);
    assert.deepEqual(runs[1].chapters,['第一章 绪论']);
    assert.deepEqual(errors,[]);
    console.log('Edge smoke OK: history, new task, import, ordering, reconnect, concurrent notes, shortcut, chapters');
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
