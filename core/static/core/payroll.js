"use strict";
const salaries = JSON.parse(document.getElementById("employee-salary-data").textContent);
const employee = document.getElementById("id_employee");
const base = document.getElementById("id_basic_salary");
const allowance = document.getElementById("id_allowances");
const deduction = document.getElementById("id_deductions");

function calculate() {
  const net = Number(base.value || 0) + Number(allowance.value || 0) - Number(deduction.value || 0);
  document.getElementById("net-salary").textContent =
    net.toLocaleString("en-IN", { style: "currency", currency: "INR" });
}

employee.addEventListener("change", () => {
  base.value = salaries[employee.value] ?? "";
  calculate();
});
[base, allowance, deduction].forEach((input) => input.addEventListener("input", calculate));
calculate();
