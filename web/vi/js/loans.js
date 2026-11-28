function loanScreen() { if (ME) $("#loan-amt").value = ME.loan.amount; }
$("#loan-form").onsubmit = async (e) => {
  e.preventDefault();
  try { await payApi("loan", { amount: Number(digits($("#loan-amt").value)) }, e.submitter); go("home"); } catch (err) { alert(err.message); }
};
