await guard();const saved=await sd.save();if(!saved)throw Error('save');
await wait(1500);await guard();const closed=await ec.closeDocument((await sel.getCurrentDocumentInfo()).tabId);
if(!closed)throw Error('close');await wait(900);const activeTab=await ec.openDocument(page);await wait(2100);await guard();
